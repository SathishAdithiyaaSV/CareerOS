# CareerOS architecture

CareerOS is a modular monolith: FastAPI serves the user-facing API, deterministic services own authority-bearing decisions, and future Celery workers will run cancellable, idempotent long-running workflows. PostgreSQL is the system of record; pgvector will store only compatible, explicitly configured embeddings.

## Current components

- `backend/app/api`: typed HTTP routes.
- `backend/app/core`: environment-derived settings.
- `backend/app/db`: SQLAlchemy models and session wiring.
- `agent_runs`, `agent_run_events`, and `audit_events`: the initial observable execution record.
- `integrations/greenhouse`: read-only adapter for the public Greenhouse Job Board API.

## Permissions

No OAuth integration is enabled in this milestone. Future GitHub access will be read-only and OAuth-scoped; Gmail will be read-only and consented. Models cannot mutate permissions, submit applications, send email, or change application status without deterministic validation.

Greenhouse discovery is the exception: it accesses only a user-requested public board token through the documented read endpoint. It has no code path for submitting an application.

Application status changes use the transition table in `services/applications.py`. Recording `APPLIED` requires an explicit confirmation flag. Each transition and its event commit in the same transaction, with a row lock to serialize concurrent updates.

## Workflow policy

Every future workflow will have a persisted run, ordered sanitized events, cancellation checkpoints, bounded retries, and a terminal status. LLMs may return validated structured data but never directly execute authoritative actions.

Job discovery is queued to a Celery worker. The worker locks the run row, ignores completed deliveries, and commits job upserts and run events together. The API-to-broker publish is not transactional; a crash between commit and publish can leave a pending run. Scheduled work, recovery, and cancellation are not yet implemented.
