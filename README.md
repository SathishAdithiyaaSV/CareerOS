# CareerOS

CareerOS is an auditable career-management agent that prepares evidence-backed job matches and tailored LaTeX resume drafts while keeping irreversible actions—such as submitting an application—behind explicit user confirmation.

## Working foundation

- FastAPI API with liveness and database readiness endpoints.
- Local PostgreSQL with pgvector and Redis through Docker Compose.
- Typed environment configuration; real credentials are never tracked.
- Initial database entities for users, agent runs, run events, and audit records.

## Architecture

```text
React dashboard -> FastAPI API -> PostgreSQL + pgvector
                              -> Redis / Celery workers
                              -> scoped provider adapters
```

## Local setup

1. Copy `.env.example` to `.env` and set only the credentials needed for features you enable.
2. Create a Python 3.11+ virtual environment and install the project: `python3 -m pip install -e '.[dev]'`.
3. Start local infrastructure: `make infra-up`. PostgreSQL binds to port 5433 by default so it will not conflict with an existing local PostgreSQL; override `POSTGRES_PORT` if needed.
4. Start the API: `make api`.
5. Open `http://localhost:8000/docs` or call `http://localhost:8000/api/v1/health`.

Run automated tests with `make test`.

## Autonomy boundary

CareerOS may prepare job matches and resume drafts after authorized data access. It does not submit applications, send email, or modify GitHub repositories. Those capabilities are intentionally absent.

## Current limitations

This initial milestone has no user authentication, migrations, frontend, external OAuth connection, job-source adapter, or resume compiler yet. Provider integrations will be added only after their official documentation is verified.
