"""Build the local agenda from persisted, classifier-approved schedule updates."""
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id
from app.db.models import Application, EmailAccount, EmailApplicationLink, EmailMessage, Job
from app.db.session import get_db
from app.services.calendar_schedule import labelled_schedule

router = APIRouter(tags=["calendar"])


def candidates(events, update):
    # Prefer the tracked role, then the mail thread. An unlinked follow-up can
    # still belong to a known thread. Never match across different applications.
    def same_role(event):
        if event["app"] and update["app"]:
            return event["app"] == update["app"]
        if event["thread"] and event["thread"] == update["thread"]:
            return True
        return (event["company"] and event["title"] and
                (event["company"], event["title"]) == (update["company"], update["title"]))

    same = [event for event in events if event["kind"] == update["kind"] and same_role(event)]
    if update["round_name"]:
        same = [e for e in same if not e["round_name"] or e["round_name"].casefold() == update["round_name"].casefold()]
        exact = [e for e in same if e["round_name"]]
        same = exact or same
    thread = [e for e in same if e["thread"] and e["thread"] == update["thread"]]
    return thread or same


def build_calendar(updates):
    events, links = [], []
    for update in updates:
        if not update["day"] or update["action"] == "link":
            if update["url"]:
                links.append(update)
            continue
        same = candidates(events, update)
        if update["action"] != "rescheduled":
            same = [e for e in same if e["day"] == update["day"] and
                    (e["when"] == update["when"] or (e["round_name"] and update["round_name"]
                     and e["round_name"].casefold() == update["round_name"].casefold()))]
        if len(same) == 1:
            target = same[0]
            for key in ("day", "when", "round_name", "url"):
                if update[key]:
                    target[key] = update[key]
            if update["url"]:
                target["link_at"] = update["received"]
        else:
            events.append(dict(update, link_at=update["received"] if update["url"] else None))
    for link in links:
        same = candidates(events, link)
        if link["day"]:
            same = [e for e in same if e["day"] == link["day"]]
        elif len(same) > 1:
            same = [e for e in same if e["day"] >= link["received"].date().isoformat()]
        if len(same) == 1:
            target = same[0]
            if not target["link_at"] or link["received"] >= target["link_at"]:
                target["url"], target["link_at"] = link["url"], link["received"]
    fields = ("id", "kind", "day", "when", "round_name", "url", "company", "title")
    return [{k: e[k] for k in fields} for e in sorted(events, key=lambda e: (e["day"], e["id"]))]


@router.get("/calendar")
def calendar(user_id: Annotated[UUID, Depends(get_current_user_id)], db: Session = Depends(get_db)):
    rows = db.execute(select(EmailMessage, Application, Job).join(EmailAccount, EmailAccount.id == EmailMessage.email_account_id)
        .outerjoin(EmailApplicationLink, EmailApplicationLink.email_message_id == EmailMessage.id)
        .outerjoin(Application, Application.id == EmailApplicationLink.application_id).outerjoin(Job, Job.id == Application.job_id)
        .where(EmailAccount.user_id == user_id, EmailMessage.classification == "JOB_RELATED",
               (EmailMessage.extracted_data.has_key("schedules") |
                EmailMessage.extracted_data["event"].astext.in_(["interview", "assessment"])),
               Application.id.is_(None) | ((Application.user_id == user_id) & Application.tracked))
        .order_by(EmailMessage.received_at.asc().nullslast(), EmailMessage.id))
    updates = []
    for message, app, job in rows:
        data = message.extracted_data
        schedules = data.get("schedules", [])
        if not any(item.get("day") for item in schedules):
            recovered = labelled_schedule(data.get("event"), data.get("details", []))
            if recovered:
                schedules = [*schedules, recovered]
        for index, item in enumerate(schedules):
            updates.append(dict(item, id=f"{message.id}-{index}", received=message.received_at or message.created_at,
                thread=message.provider_thread_id, app=app.id if app else None,
                company=job.company if job else data.get("company"), title=job.title if job else data.get("role")))
    return build_calendar(updates)
