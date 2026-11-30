"""Short-lived, transaction-independent worker telemetry. Never accept provider payloads."""
import json
from datetime import UTC, datetime
from functools import lru_cache
from uuid import UUID

from celery import current_task
from redis import Redis, RedisError

from app.core.config import get_settings

RETENTION = 7 * 86400


@lru_cache(maxsize=1)
def store():
    return Redis.from_url(get_settings().redis_url, decode_responses=True,
                          socket_connect_timeout=1, socket_timeout=1)


def keys(run_id):
    prefix = f"careeros:monitor:{run_id}"
    return prefix + ":summary", prefix + ":events"


def emit(kind, step, reason, **counters):
    request = current_task.request if current_task else None
    if not request or not request.id or not request.args:
        return
    try:
        run_id = UUID(str(request.args[0]))
    except ValueError:
        return
    # Persist a safe, ordered copy independently from short-lived Redis telemetry.
    # Do not include provider payloads, message content, tokens, or URLs here.
    try:
        from app.services.run_journal import append
        from app.db.session import SessionLocal

        with SessionLocal.begin() as db:
            append(db, run_id, kind, step, reason, counters)
    except Exception:
        # Monitoring must not break or retry a workflow because the journal is unavailable.
        pass
    summary, events = keys(run_id)
    event = dict(at=datetime.now(UTC).isoformat(), kind=kind, step=step, reason=reason)
    try:
        with store().pipeline() as pipe:
            pipe.hset(summary, mapping=event)
            for key, amount in counters.items():
                pipe.hincrby(summary, key, amount)
            pipe.lpush(events, json.dumps(event))
            pipe.ltrim(events, 0, 99)
            pipe.expire(summary, RETENTION)
            pipe.expire(events, RETENTION)
            pipe.execute()
    except RedisError:
        # Monitoring must not retry or roll back a business action.
        pass


def generate(client, reason, *, model, **kwargs):
    emit("Tool", "Gemini · " + model, reason, requests=1)
    response = client.models.generate_content(model=model, **kwargs)
    usage = getattr(response, "usage_metadata", None)
    prompt = getattr(usage, "prompt_token_count", None)
    total = getattr(usage, "total_token_count", None)
    if isinstance(prompt, int) and isinstance(total, int) and total >= prompt:
        cached = min(prompt, getattr(usage, "cached_content_token_count", 0) or 0)
        counts = dict(input_tokens=prompt, output_tokens=total-prompt, metered=1)
        # Standard text list prices in nano-USD per token, including thinking.
        if model == "gemini-3.5-flash-lite":
            counts.update(priced=1, nano_usd=(prompt-cached)*300 + cached*30 + (total-prompt)*2500)
        emit("Usage", model, f"Provider reported {total} tokens for this response.", **counts)
    return response
