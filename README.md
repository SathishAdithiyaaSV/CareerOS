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
- Queued GitHub scans of up to 30 owned public non-fork, non-archived repositories, retaining bounded README text and revision references.
- Queued LaTeX/PDF generation from selected projects' confirmed evidence, with immutable versions and authenticated downloads.
- A per-user stop switch for queued and in-flight supported workflows, with cooperative cancellation acknowledgements.
- Deterministic evaluation of user-supplied graduation-year constraints and profile skill overlap; incomplete evidence remains unknown.
- On-demand Gemini extraction of job requirements, with exact source quotations and an explicit review label.

## Architecture

```text
React dashboard -> FastAPI API -> PostgreSQL + pgvector
                              -> Redis / Celery workers
                              -> scoped provider adapters
```

## Local setup

1. Copy `.env.example` to `.env`, replace `SECRET_KEY` with a unique random value (for example, generate one with `openssl rand -hex 32`), and set credentials for the features you enable. For GitHub OAuth, generate `TOKEN_ENCRYPTION_KEY` with `python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'` after installing dependencies. Keep this key stable and private; changing it makes existing stored tokens unreadable.
2. Create a Python 3.11+ virtual environment and install the project: `python3 -m pip install -e '.[dev]'`.
3. Start local infrastructure: `make infra-up`. PostgreSQL binds to port 5433 by default so it will not conflict with an existing local PostgreSQL; override `POSTGRES_PORT` if needed.
4. Apply database migrations: `make migrate`.
5. Start the worker in a separate terminal: `make worker`. Create the ignored local `data` directory (`mkdir -p data`) and start recovery scheduling in another terminal with `make scheduler`. Start the API: `make api`.
6. Install the dashboard with `cd frontend && npm ci`, then start it with `make frontend` from the repository root. Open `http://localhost:5173`. The API documentation is at `http://localhost:8000/docs`.

Run automated tests with `make test`.
To run the PostgreSQL integration checks against the migrated local database, run `CAREEROS_INTEGRATION_TESTS=1 python3 -m pytest backend/tests/integration`.
To build and test the isolated resume compiler, run `make compiler-image` and `CAREEROS_COMPILER_TESTS=1 python3 -m pytest backend/tests/integration/test_resume_compiler_container.py`.

## Autonomy boundary

CareerOS may prepare job matches and resume drafts after authorized data access. It does not submit applications, send email, or modify GitHub repositories. Those capabilities are intentionally absent.

## Current limitations

The dashboard supports login, profile editing, manual project evidence, resume generation and downloads, Greenhouse discovery, application tracking, and run summaries. GitHub OAuth and scanning are implemented for public information; configure the exact callback URL in GitHub and `.env`. Provider calls have been tested with mocks, not a live authorization. Scans cover only the first 30 repositories, filter forks and archived repositories, and do not yet extract project profiles or embeddings. The run output reports whether results may be truncated. Disconnect deletes the local token but does not revoke it at GitHub or delete previously scanned evidence. Gmail OAuth, scheduled monitoring, and semantic project retrieval are not implemented yet. On-demand requirement analysis sends the public job description to Gemini and marks its output for review; an exact quotation does not by itself prove the model interpreted it correctly. A synthetic live extraction was verified with the configured key and `gemini-3.5-flash-lite`. Resume generation compiles exact, user-confirmed project evidence; it does not yet tailor content with an LLM. The worker and compiler image must be available to generate a resume, and every selected project needs a confirmed statement. Discovery needs board tokens supplied by the user and never calls an ATS application-submission endpoint. The scheduler periodically republishes old pending runs to recover a missed API-to-broker handoff; it must be running for recovery.

The initial email classifier candidate is published as ONNX artifacts, without the PyTorch weights needed by the brief's initial Transformers/PyTorch runtime. No classifier inference or calibrated threshold is implemented yet; email classification defaults to uncertain. See the [model card](https://huggingface.co/mattohan/job-tracker-email-classifier).
