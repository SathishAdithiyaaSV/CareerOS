# CareerOS

CareerOS is an auditable career-management agent that prepares evidence-backed job matches and tailored LaTeX resume drafts while keeping irreversible actions—such as submitting an application—behind explicit user confirmation.

## Working foundation

- FastAPI API with liveness and database readiness endpoints.
- Local PostgreSQL with pgvector and Redis through Docker Compose.
- Typed environment configuration; real credentials are never tracked.
- Initial database entities for users, agent runs, run events, and audit records.
- Read-only Greenhouse public-board discovery with normalized, idempotently upserted jobs.
- Application tracking with validated transitions, explicit confirmation for applied status, and a history of events.
- Authenticated run history and per-run source events.
- User-scoped project records with explicitly user-confirmed evidence.
- Queued GitHub scans of up to 500 owned public non-fork, non-archived repositories, creating linked projects and retaining bounded README text and revision references.
- Queued LaTeX/PDF generation from selected projects' confirmed evidence, with immutable versions and authenticated downloads.
- A per-user stop switch for queued and in-flight supported workflows, with cooperative cancellation acknowledgements.
- Deterministic evaluation of user-supplied graduation-year constraints and profile skill overlap; incomplete evidence remains unknown.
- On-demand Gemini extraction of job requirements, with exact source quotations and an explicit review label.
- Local 384-dimensional MiniLM embeddings and pgvector ranking of confirmed project evidence against jobs.
- Read-only Gmail metadata synchronization with a manual review queue and opt-in periodic sync.
- Opt-in hourly Greenhouse and daily GitHub checks, plus a per-user stop switch.

## Architecture

```text
React dashboard -> FastAPI API -> PostgreSQL + pgvector
                              -> Redis / Celery workers
                              -> scoped provider adapters
```

## Local setup

1. Copy `.env.example` to `.env`, replace `SECRET_KEY` with a unique random value (for example, generate one with `openssl rand -hex 32`), and set credentials for the features you enable. For GitHub OAuth, generate `TOKEN_ENCRYPTION_KEY` with `python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'` after installing dependencies. Keep this key stable and private; changing it makes existing stored tokens unreadable.
2. Create and activate a Python 3.11+ virtual environment. To avoid downloading GPU libraries for CPU-only development, first run `python3 -m pip install torch --index-url https://download.pytorch.org/whl/cpu`, then install the project with `python3 -m pip install -e '.[dev]'`.
3. Start local infrastructure: `make infra-up`. PostgreSQL binds to port 5433 by default so it will not conflict with an existing local PostgreSQL; override `POSTGRES_PORT` if needed.
4. Apply database migrations: `make migrate`.
5. Start the worker in a separate terminal: `make worker`. Create the ignored local `data` directory (`mkdir -p data`) and start recovery scheduling in another terminal with `make scheduler`. Start the API: `make api`.
6. Install the dashboard with `cd frontend && npm ci`, then start it with `make frontend` from the repository root. Open `http://localhost:5173`. The API documentation is at `http://localhost:8000/docs`.

Run automated tests with `make test`.
To run the PostgreSQL integration checks against the migrated local database, run `CAREEROS_INTEGRATION_TESTS=1 python3 -m pytest backend/tests/integration`.
To build and test the isolated resume compiler, run `make compiler-image` and `CAREEROS_COMPILER_TESTS=1 python3 -m pytest backend/tests/integration/test_resume_compiler_container.py`.
The local embedding model downloads its pinned weights on first use and caches them locally; inference runs on CPU. To test it, run `CAREEROS_MODEL_TESTS=1 python3 -m pytest backend/tests/integration/test_local_embedding_model.py`. Project and job text are not sent to a cloud embedding provider.

## Autonomy boundary

CareerOS may prepare job matches and resume drafts after authorized data access. It does not submit applications, send email, or modify GitHub repositories. Those capabilities are intentionally absent.

## Current limitations

GitHub OAuth and public repository scanning have been exercised with a live account; Gmail OAuth still has mocked integration tests only. Configure their exact callback URLs in provider settings and `.env`: GitHub defaults to `http://localhost:8000/api/auth/github/callback`, and Gmail defaults to `http://localhost:8000/api/auth/gmail/callback`. Register the Gmail address as an authorized redirect URI for the Google OAuth client. GitHub scans cover at most 500 repositories and exclude forks and archived repositories; the run reports possible truncation. Each scanned repository is represented as a project, but repository descriptions and Gemini suggestions are not automatically confirmed resume evidence. GitHub disconnect removes the local token, not the provider authorization or previously scanned evidence.

Gmail sync processes only new incoming messages in the inbox after a connection checkpoint. It skips sent mail, drafts, messages no longer in the inbox, and older messages; it fetches sender, subject, and thread metadata only, not bodies, and does not send private mail to Gemini. It uses Gmail's arrival timestamp and the local clock, which must be accurate. Existing accounts establish a fresh checkpoint on their next sync after this update; messages arriving before that checkpoint are not imported. Previously stored metadata is retained. If Gmail history expires, automatic sync stops instead of reading old inbox messages. Use **Start from now** to explicitly skip the gap and establish a new checkpoint, then re-enable periodic sync if desired. All messages remain uncertain until a user reviews them. The suggested classifier has ONNX-only weights, so local classifier inference is not implemented; there are no calibrated confidence thresholds or automatic email-to-application updates. User-confirmed links may optionally update application status through the transition rules. Disconnect removes the local refresh token and disables scheduling, but retains message metadata and does not revoke provider access. Gmail `gmail.readonly` is a restricted Google scope and consent/testing may require Google project configuration.

The local MiniLM model is pinned to a specific revision and 384 dimensions; matching indexes the first 100 projects with user-confirmed evidence and is a ranking heuristic, not evidence of eligibility or skills. Project facts and job descriptions may be truncated for model input. On-demand Gemini analysis sends selected public job descriptions or README content to Google, and output requires human review even when quotations match. Resume generation compiles exact confirmed statements; it does not yet tailor content with an LLM. The worker and compiler image must be available, and every selected project needs a confirmed statement. Discovery needs board tokens and never calls an application-submission endpoint. The scheduler must run for periodic checks and recovery; it processes up to 100 accounts or controls per tick, and there is no push notification integration. This is not yet the complete end-to-end product described in the brief.

The initial email classifier candidate is published as ONNX artifacts, without the PyTorch weights needed by the brief's initial Transformers/PyTorch runtime. No classifier inference or calibrated threshold is implemented yet; email classification defaults to uncertain. See the [model card](https://huggingface.co/mattohan/job-tracker-email-classifier).
