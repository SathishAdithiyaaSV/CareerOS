# CareerOS architecture

CareerOS is a modular monolith: FastAPI serves the user-facing API, deterministic services own authority-bearing decisions, and future Celery workers will run cancellable, idempotent long-running workflows. PostgreSQL is the system of record; pgvector will store only compatible, explicitly configured embeddings.

## Current components

- `backend/app/api`: typed HTTP routes.
- `backend/app/core`: environment-derived settings.
- `backend/app/db`: SQLAlchemy models and session wiring.
- `agent_runs`, `agent_run_events`, and `audit_events`: the initial observable execution record.
- `integrations/greenhouse`: read-only adapter for the public Greenhouse Job Board API.

## Permissions

GitHub OAuth is available for public information with no requested scopes and encrypted token storage. The worker scans at most the first 30 owned public repositories, excludes forks and archived repositories, and stores bounded README content with path and revision; it never executes repository code or changes user-confirmed project facts. Live provider verification and pagination remain unfinished. Gmail access is read-only and consented. Models cannot mutate permissions, submit applications, send email, or change application status without deterministic validation.

Greenhouse discovery is the exception: it accesses only a user-requested public board token through the documented read endpoint. It has no code path for submitting an application.

Application status changes use the transition table in `services/applications.py`. Recording `APPLIED` requires an explicit confirmation flag. Each transition and its event commit in the same transaction, with a row lock to serialize concurrent updates.

## Workflow policy

Every future workflow will have a persisted run, ordered sanitized events, cancellation checkpoints, bounded retries, and a terminal status. LLMs may return validated structured data but never directly execute authoritative actions.

Job discovery is queued to a Celery worker. The worker locks the run row, ignores completed deliveries, and commits job upserts and run events together. Celery Beat republishes old pending runs to recover a missed API-to-broker handoff and schedules opted-in source checks.
The per-user monitoring switch blocks new runs. Workers cooperatively check for a stop and acquire a control-row lock before committing; cancelled work rolls back and records a cancellation acknowledgement. In-flight external calls can finish before the checkpoint.

The proposed `mattohan/job-tracker-email-classifier` model card lists ONNX weights only, a genuine blocker for the specified initial PyTorch inference path. The application has not silently substituted a runtime. Gmail sync reads metadata using the restricted read-only scope, stores no bodies, and sends every message to manual review; no inference or automated status changes are performed. User-confirmed review can link a message and request a validated state transition. Sync starts at the connection checkpoint and considers only new incoming messages still labeled INBOX, excluding SENT and DRAFT. Expired history stops automatic sync; an explicit start-from-now action skips the gap without scanning historical inbox messages.

Semantic matching uses local CPU `sentence-transformers/all-MiniLM-L6-v2` revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41` and PostgreSQL vectors of dimension 384. Only user-confirmed project statements are embedded. Similarity is a ranking heuristic, not proof of a skill or eligibility. Model and dimension changes require a migration and reindexing; they are not mixed.

GitHub README analysis uses Gemini only after an explicit request. It validates exact supporting excerpts and stores suggestions on the run for human review; it does not promote model output to confirmed facts. Scheduled Greenhouse, GitHub, and Gmail runs are opt-in and use account/control row locks, pending-run checks, cancellation checkpoints, and the existing recovery scheduler.

Job requirements use the official Gemini SDK on demand. The model receives the public job description as untrusted text, has no tools, and returns a validated schema. Exact evidence quotations are checked against the source, but semantic correctness and mandatory status still require human review; this output does not drive eligibility or state changes. `gemini-3.5-flash-lite` is the configurable default because Google's current documentation deprecates `gemini-2.5-flash` for new users.
