import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

from cryptography.fernet import Fernet
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id
from app.core.config import get_settings
from app.db.models import AgentRun, AuditEvent, GitHubConnection, MonitoringControl, OAuthState
from app.workers.tasks import scan_github_task
from app.db.session import get_db
from app.integrations.github.oauth import OAuthError, authorization_url, exchange_code

router = APIRouter(tags=["github"])
UserId = Annotated[UUID, Depends(get_current_user_id)]


class ConnectionResponse(BaseModel):
    connected: bool
    login: str | None = None


def _cipher() -> Fernet:
    try:
        return Fernet(get_settings().token_encryption_key.encode())
    except (ValueError, TypeError):
        raise HTTPException(503, "Token encryption key is not configured")


@router.post("/api/v1/profile/github/connect")
def connect(user_id: UserId, db: Session = Depends(get_db)):
    settings = get_settings()
    if not settings.github_client_id or not settings.github_client_secret:
        raise HTTPException(503, "GitHub OAuth is not configured")
    _cipher()
    state = secrets.token_urlsafe(32)
    db.add(OAuthState(state_hash=hashlib.sha256(state.encode()).hexdigest(), user_id=user_id,
                      provider="github", expires_at=datetime.now(UTC) + timedelta(minutes=10)))
    db.commit()
    return {"authorization_url": authorization_url(settings.github_client_id, settings.github_redirect_uri, state)}


@router.get("/api/v1/profile/github", response_model=ConnectionResponse)
def connection(user_id: UserId, db: Session = Depends(get_db)):
    record = db.get(GitHubConnection, user_id)
    return ConnectionResponse(connected=record is not None, login=record.login if record else None)


@router.delete("/api/v1/profile/github", status_code=204)
def disconnect(user_id: UserId, db: Session = Depends(get_db)):
    db.execute(delete(GitHubConnection).where(GitHubConnection.user_id == user_id))
    db.add(AuditEvent(user_id=user_id, action="github.disconnected", resource_type="github_connection", resource_id=None, details={}))
    db.commit()


@router.get("/api/auth/github/c", response_class=HTMLResponse)
@router.get("/api/auth/github/callback", response_class=HTMLResponse)
@router.get("/api/v1/auth/github/callback", response_class=HTMLResponse)
def callback(code: str, state: str, db: Session = Depends(get_db)):
    if len(state) > 256 or len(code) > 2048:
        raise HTTPException(400, "Invalid OAuth response")
    digest = hashlib.sha256(state.encode()).hexdigest()
    # Consume the state atomically before contacting the provider; replay fails.
    user_id = db.execute(delete(OAuthState).where(OAuthState.state_hash == digest, OAuthState.provider == "github", OAuthState.expires_at > datetime.now(UTC)).returning(OAuthState.user_id)).scalar_one_or_none()
    db.commit()
    if user_id is None:
        raise HTTPException(400, "Invalid or expired OAuth state")
    settings = get_settings()
    try:
        token, github_id, login = exchange_code(settings.github_client_id, settings.github_client_secret, settings.github_redirect_uri, code)
    except OAuthError:
        raise HTTPException(502, "GitHub authorization failed")
    encrypted = _cipher().encrypt(token.encode()).decode()
    record = db.get(GitHubConnection, user_id, with_for_update=True)
    if record is None:
        db.add(GitHubConnection(user_id=user_id, github_user_id=github_id, login=login, encrypted_token=encrypted))
    else:
        record.github_user_id, record.login, record.encrypted_token = github_id, login, encrypted
    db.add(AuditEvent(user_id=user_id, action="github.connected", resource_type="github_connection", resource_id=None, details={}))
    enabled = db.scalar(select(MonitoringControl.enabled).where(MonitoringControl.user_id == user_id))
    scan = None
    if enabled:
        scan = AgentRun(user_id=user_id, workflow_type="github_scan", status="PENDING",
                        input={"trigger": "github_connect", "github_user_id": github_id})
        db.add(scan)
    db.commit()
    message = "GitHub connected. Monitoring is paused."
    if scan:
        message = "GitHub connected. Repository sync and skill indexing are queued."
        try:
            scan_github_task.delay(str(scan.id))
        except Exception:
            # The recovery scheduler republishes committed pending runs.
            message = "GitHub connected. Repository sync is pending worker queue recovery."
    return HTMLResponse(f"<html><body><p>{message} Return to Projects to see the result.</p></body></html>",
                        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
