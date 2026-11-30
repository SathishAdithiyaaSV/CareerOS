"""Append safe, explicitly selected workflow facts. Provider bodies stay out of the journal."""
from contextvars import ContextVar
from functools import wraps
from uuid import UUID

from celery import current_task
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy import bindparam

from app.db.session import SessionLocal

_bound = ContextVar("journal_run", default=None)
INSERT = text("""INSERT INTO run_journal(run_id,kind,step,reason,details)
                 VALUES(:run_id,:kind,:step,:reason,:details)""").bindparams(bindparam("details", type_=JSONB))


def workflow(fn):
    @wraps(fn)
    def bound(run_id):
        token = _bound.set(UUID(str(run_id)))
        try:
            return fn(run_id)
        finally:
            _bound.reset(token)
    return bound


def active_run():
    request = current_task.request if current_task else None
    if request and request.id and _bound.get():
        return _bound.get(), request.id
    return None


def append(db, run_id, kind, step, reason, details):
    db.execute(INSERT, dict(run_id=run_id, kind=kind, step=step, reason=reason, details=details))


def record(kind, step, reason, **details):
    active = active_run()
    if active:
        run_id, attempt = active
        with SessionLocal.begin() as db:
            append(db, run_id, kind, step, reason, {**details, "delivery_id": attempt})


def http_call(label, send, url, **kwargs):
    """Log the operation and status, excluding request headers, URLs and response bodies."""
    record("Request", label, "Contact provider.")
    try:
        response = send(url, **kwargs)
    except Exception as exc:
        record("Failure", label, "Transport failed.", error_type=type(exc).__name__)
        raise
    record("Response", label, "Received HTTP response.", status_code=response.status_code)
    return response
