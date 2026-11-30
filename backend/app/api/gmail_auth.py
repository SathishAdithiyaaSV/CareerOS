import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id
from app.api.github_auth import _cipher
from app.core.config import get_settings
from app.db.models import AgentRun, Application, AuditEvent, EmailAccount, EmailApplicationLink, EmailMessage, Job, OAuthState
from app.db.session import get_db
from app.integrations.gmail.oauth import GmailError, authorization_url, exchange_code
from app.integrations.gmail.client import GmailClient
from app.services.monitoring import ensure_enabled
from app.workers.tasks import sync_gmail_task
from app.services.applications import transition
from pydantic import BaseModel

router = APIRouter(tags=["gmail"])
UserId = Annotated[UUID, Depends(get_current_user_id)]


@router.post("/api/v1/email/connect")
def connect(user_id: UserId, db: Session = Depends(get_db)):
    settings = get_settings()
    if not settings.google_client_id or not settings.google_client_secret:
        raise HTTPException(503, "Google OAuth is not configured")
    _cipher()
    state = secrets.token_urlsafe(32)
    db.add(OAuthState(state_hash=hashlib.sha256(state.encode()).hexdigest(), user_id=user_id, provider="gmail", expires_at=datetime.now(UTC) + timedelta(minutes=10)))
    db.commit()
    return {"authorization_url": authorization_url(settings.google_client_id, settings.google_redirect_uri, state)}


@router.get("/api/auth/gmail/callback", response_class=HTMLResponse)
@router.get("/api/v1/email/callback", response_class=HTMLResponse)
def callback(code: str, state: str, db: Session = Depends(get_db)):
    if len(code) > 2048 or len(state) > 256:
        raise HTTPException(400, "Invalid OAuth response")
    user_id = db.execute(delete(OAuthState).where(OAuthState.state_hash == hashlib.sha256(state.encode()).hexdigest(), OAuthState.provider == "gmail", OAuthState.expires_at > datetime.now(UTC)).returning(OAuthState.user_id)).scalar_one_or_none()
    db.commit()
    if user_id is None:
        raise HTTPException(400, "Invalid or expired OAuth state")
    settings = get_settings()
    started_at = datetime.now(UTC)
    started_at = started_at.replace(microsecond=(started_at.microsecond // 1000) * 1000)
    try:
        refresh, email, history_id = exchange_code(settings.google_client_id, settings.google_client_secret, settings.google_redirect_uri, code)
    except GmailError:
        raise HTTPException(502, "Gmail authorization failed")
    account = db.scalar(select(EmailAccount).where(EmailAccount.user_id == user_id).with_for_update())
    if account and account.email.casefold() != email.casefold():
        raise HTTPException(409, "A different Gmail account is already associated with this user")
    encrypted = _cipher().encrypt(refresh.encode()).decode()
    if account is None:
        db.add(EmailAccount(user_id=user_id, email=email, encrypted_refresh_token=encrypted, active=True, history_id=history_id, monitoring_started_at=started_at))
    else:
        account.encrypted_refresh_token, account.active = encrypted, True
        account.history_id, account.monitoring_started_at = history_id, started_at
    db.add(AuditEvent(user_id=user_id, action="gmail.connected", resource_type="email_account", resource_id=None, details={}))
    db.commit()
    return HTMLResponse("<html><body><p>Gmail connected. You may close this window and return to CareerOS.</p></body></html>", headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


@router.get("/api/v1/email/account")
def account(user_id: UserId, db: Session = Depends(get_db)):
    record = db.scalar(select(EmailAccount).where(EmailAccount.user_id == user_id))
    return {"connected": bool(record and record.active), "email": record.email if record else None, "auto_sync": record.auto_sync if record else False, "cloud_analysis_enabled": record.cloud_analysis_enabled if record else False, "last_sync_at": record.last_sync_at if record else None}


@router.delete("/api/v1/email/account", status_code=204)
def disconnect(user_id: UserId, db: Session = Depends(get_db)):
    record = db.scalar(select(EmailAccount).where(EmailAccount.user_id == user_id).with_for_update())
    if record:
        record.active = False
        record.auto_sync = False
        record.cloud_analysis_enabled = False
        record.encrypted_refresh_token = ""
    db.add(AuditEvent(user_id=user_id, action="gmail.disconnected", resource_type="email_account", resource_id=None, details={}))
    db.commit()


class SyncConfig(BaseModel):
    auto_sync: bool | None = None
    cloud_analysis_enabled: bool | None = None


@router.patch("/api/v1/email/account")
def configure(payload: SyncConfig, user_id: UserId, db: Session = Depends(get_db)):
    record = db.scalar(select(EmailAccount).where(EmailAccount.user_id == user_id).with_for_update())
    if not record or not record.active:
        raise HTTPException(404, "Connect Gmail first")
    if payload.auto_sync is not None:
        record.auto_sync = payload.auto_sync
    if payload.cloud_analysis_enabled is not None:
        record.cloud_analysis_enabled = payload.cloud_analysis_enabled
    db.add(AuditEvent(user_id=user_id, action="gmail.settings_changed", resource_type="email_account", resource_id=str(record.id), details={"auto_sync": record.auto_sync, "cloud_analysis_enabled": record.cloud_analysis_enabled}))
    db.commit()
    return {"auto_sync": record.auto_sync, "cloud_analysis_enabled": record.cloud_analysis_enabled}


@router.post("/api/v1/email/sync", status_code=202)
def sync(user_id: UserId, db: Session = Depends(get_db)):
    ensure_enabled(db, user_id)
    if not db.scalar(select(EmailAccount.active).where(EmailAccount.user_id == user_id)):
        raise HTTPException(409, "Connect Gmail first")
    existing = db.scalar(select(AgentRun).where(AgentRun.user_id == user_id, AgentRun.workflow_type == "gmail_sync", AgentRun.status.in_(["PENDING", "RUNNING"])).order_by(AgentRun.created_at).limit(1))
    if existing:
        return {"run_id": str(existing.id), "status": existing.status, "reused": True}
    record = db.scalar(select(EmailAccount).where(EmailAccount.user_id == user_id).with_for_update())
    if not record or not record.active:
        raise HTTPException(409, "Connect Gmail first")
    existing = db.scalar(select(AgentRun).where(AgentRun.user_id == user_id, AgentRun.workflow_type == "gmail_sync", AgentRun.status.in_(["PENDING", "RUNNING"])).order_by(AgentRun.created_at).limit(1))
    if existing:
        result = {"run_id": str(existing.id), "status": existing.status, "reused": True}
        db.commit()
        return result
    run = AgentRun(user_id=user_id, workflow_type="gmail_sync", status="PENDING", input={})
    db.add(run)
    db.commit()
    try:
        sync_gmail_task.delay(str(run.id))
    except Exception:
        run.status = "FAILED"
        run.error = "Could not enqueue Gmail sync"
        db.commit()
        raise HTTPException(503, "Gmail queue unavailable")
    return {"run_id": str(run.id), "status": "PENDING", "reused": False}


@router.post("/api/v1/email/start-from-now")
def start_from_now(user_id: UserId, db: Session = Depends(get_db)):
    """Explicitly skip any unprocessed gap and resume from the current mailbox state."""
    ensure_enabled(db, user_id)
    account = db.scalar(select(EmailAccount).where(EmailAccount.user_id == user_id).with_for_update())
    if not account or not account.active:
        raise HTTPException(409, "Connect Gmail first")
    try:
        refresh = _cipher().decrypt(account.encrypted_refresh_token.encode()).decode()
        client = GmailClient(refresh)
        try:
            history_id, started_at = client.current_checkpoint()
        finally:
            client.close()
    except Exception:
        raise HTTPException(502, "Could not obtain a current Gmail checkpoint")
    account.history_id, account.monitoring_started_at = history_id, started_at
    db.add(AuditEvent(user_id=user_id, action="gmail.started_from_now", resource_type="email_account", resource_id=str(account.id), details={}))
    db.commit()
    return {"status": "started_from_now", "monitoring_started_at": started_at}


@router.get("/api/v1/email/messages")
def recruitment_messages(user_id: UserId, db: Session = Depends(get_db)):
    query = (select(EmailMessage, Application.id, Job.company, Job.title)
             .join(EmailAccount, EmailAccount.id == EmailMessage.email_account_id)
             .outerjoin(EmailApplicationLink, EmailApplicationLink.email_message_id == EmailMessage.id)
             .outerjoin(Application, (Application.id == EmailApplicationLink.application_id) & (Application.user_id == user_id))
             .outerjoin(Job, Job.id == Application.job_id)
             .where(EmailAccount.user_id == user_id, EmailMessage.classification != "NOT_JOB_RELATED",
                    (EmailMessage.local_category == "JOB_RELATED") | (Application.id.is_not(None)))
             .order_by(EmailMessage.received_at.desc().nullslast(), EmailMessage.id))
    return [{"id": m.id, "sender": m.sender, "subject": m.subject, "received_at": m.received_at,
             "application_id": app_id, "company": company, "title": title,
             "event": (m.extracted_data or {}).get("event"),
             "bucket": "matched" if app_id else "unmatched" if m.analysis_status == "UNMATCHED" else "unanalyzed"}
            for m, app_id, company, title in db.execute(query)]


@router.get("/api/v1/email/reviews")
def reviews(user_id: UserId, db: Session = Depends(get_db)):
    account = db.scalar(select(EmailAccount).where(EmailAccount.user_id == user_id))
    if account is None:
        return []
    messages = db.scalars(select(EmailMessage).where(EmailMessage.email_account_id == account.id, EmailMessage.classification == "UNCERTAIN").order_by(EmailMessage.received_at.desc().nullslast()).limit(100)).all()
    return [{"id": str(m.id), "sender": m.sender, "subject": m.subject, "received_at": m.received_at, "classification": m.classification, "classifier_label": m.classifier_label, "classifier_score": m.classifier_score, "local_category": m.local_category, "analysis_status": m.analysis_status, "extracted_data": m.extracted_data} for m in messages]


class ReviewConfirmation(BaseModel):
    application_id: UUID
    status: str | None = None


def owned_message(db: Session, user_id: UUID, message_id: UUID) -> EmailMessage:
    message = db.scalar(select(EmailMessage).join(EmailAccount, EmailAccount.id == EmailMessage.email_account_id)
                        .where(EmailMessage.id == message_id, EmailAccount.user_id == user_id).with_for_update(of=EmailMessage))
    if not message:
        raise HTTPException(404, "Message not found")
    if message.classification != "UNCERTAIN":
        raise HTTPException(409, "Message has already been reviewed")
    return message


@router.post("/api/v1/email/reviews/{message_id}/confirm")
def confirm_review(message_id: UUID, payload: ReviewConfirmation, user_id: UserId, db: Session = Depends(get_db)):
    message = owned_message(db, user_id, message_id)
    application = db.scalar(select(Application).where(Application.id == payload.application_id, Application.user_id == user_id, Application.tracked).with_for_update())
    if not application:
        raise HTTPException(404, "Application not found")
    if payload.status:
        if payload.status == "APPLIED":
            raise HTTPException(422, "Confirm submission separately before linking email")
        try:
            event = transition(application, payload.status)
        except ValueError as error:
            raise HTTPException(422, str(error))
        event.source = "user_confirmed_email"
        db.add(event)
    db.add(EmailApplicationLink(email_message_id=message.id, application_id=application.id, confirmed_by_user=True))
    message.classification = "JOB_RELATED"
    db.add(AuditEvent(user_id=user_id, action="gmail.review_confirmed", resource_type="application", resource_id=str(application.id), details={"message_id": str(message.id), "new_status": payload.status}))
    db.commit()
    return {"status": "confirmed"}


@router.post("/api/v1/email/reviews/{message_id}/reject")
def reject_review(message_id: UUID, user_id: UserId, db: Session = Depends(get_db)):
    message = owned_message(db, user_id, message_id)
    message.classification = "NOT_JOB_RELATED"
    db.add(AuditEvent(user_id=user_id, action="gmail.review_rejected", resource_type="email_message", resource_id=str(message.id), details={}))
    db.commit()
    return {"status": "rejected"}
