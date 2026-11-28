# CareerOS architecture

CareerOS is a modular monolith: FastAPI serves the user-facing API, deterministic services own authority-bearing decisions, and future Celery workers will run cancellable, idempotent long-running workflows. PostgreSQL is the system of record; pgvector will store only compatible, explicitly configured embeddings.

## Current components

- `backend/app/api`: typed HTTP routes.
- `backend/app/core`: environment-derived settings.
- `backend/app/db`: SQLAlchemy models and session wiring.
- `agent_runs`, `agent_run_events`, and `audit_events`: the initial observable execution record.

## Permissions

No external integration is enabled in this milestone. Future GitHub access will be read-only and OAuth-scoped; Gmail will be read-only and consented. Models cannot mutate permissions, submit applications, send email, or change application status without deterministic validation.

## Workflow policy

Every future workflow will have a persisted run, ordered sanitized events, cancellation checkpoints, bounded retries, and a terminal status. LLMs may return validated structured data but never directly execute authoritative actions.
