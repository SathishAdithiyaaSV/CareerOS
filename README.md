# CareerOS

CareerOS is an auditable career-management agent that prepares evidence-backed job matches and tailored LaTeX resume drafts while keeping irreversible actions—such as submitting an application—behind explicit user confirmation.

## Working foundation

- FastAPI API with liveness and database readiness endpoints.
- Local PostgreSQL with pgvector and Redis through Docker Compose.
- Typed environment configuration; real credentials are never tracked.
- Initial database entities for users, agent runs, run events, and audit records.
- One-click discovery from Google Careers (first results page), Stripe (Greenhouse), Palantir (Lever), and OpenAI (Ashby). Each board contributes up to 30 postings per run. Paste a public HTTPS posting in Opportunities to add it to Applications. Supported links include these boards and employer pages with a single JobPosting JSON-LD record.
- Application tracking with validated transitions, explicit confirmation for applied status, and a history of events.
- Authenticated run history and per-run source events.
- User-scoped project records with explicitly user-confirmed evidence.
- Queued GitHub scans of up to 500 owned public non-fork, non-archived repositories, creating linked projects and retaining bounded README text and revision references.
- Queued LaTeX/PDF generation from selected projects' confirmed evidence, with immutable versions and authenticated downloads.
- A per-user stop switch for queued and in-flight supported workflows, with cooperative cancellation acknowledgements.
- Deterministic evaluation of user-supplied graduation-year constraints and profile skill overlap; incomplete evidence remains unknown.
- On-demand Gemini extraction of job requirements, with exact source quotations and an explicit review label.
- Local 384-dimensional MiniLM embeddings and pgvector ranking of confirmed project evidence against jobs.
- Read-only Gmail synchronization with local email classification, automatic application matching and a separate unmatched inbox.
- Opt-in hourly career-site discovery and daily GitHub checks, plus a per-user stop switch.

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

GitHub OAuth and public repository scanning have been exercised with a live account; Gmail OAuth still has mocked integration tests only. Configure their exact callback URLs in provider settings and `.env`: GitHub defaults to `http://localhost:8000/api/auth/github/callback`, and Gmail defaults to `http://localhost:8000/api/auth/gmail/callback`. Register the Gmail address as an authorized redirect URI for the Google OAuth client. Completing GitHub OAuth automatically queues a repository scan when monitoring is enabled. The scan extracts demonstrated skills from project evidence with Gemini, embeds those skills locally, and persists the vectors in PostgreSQL. Reconnects, manual syncs and scheduled scans reuse matching indexes for unchanged evidence. The Projects page reports indexing failures separately so a later sync can retry them. GitHub scans cover at most 500 repositories and exclude forks and archived repositories; the run reports possible truncation. Each scanned repository is represented as a project, but repository descriptions and Gemini suggestions are not automatically confirmed resume evidence. GitHub disconnect removes the local token, not the provider authorization or previously scanned evidence.

Gmail sync processes only new incoming messages still in the inbox after the connection checkpoint. It skips sent mail, drafts, and older messages. CareerOS temporarily reads bounded message text for local classification, excluding attachments and quoted history; message bodies are not stored. Enable automatic matching on the Email screen to schedule sync and allow Gemini to receive job-related mail and matching details for all of your applications. Only positive local classifications pass through. Gemini returns the email type and a candidate application ID, or null for an unmatched message. CareerOS validates the ID before saving the link. Other incoming mail is ignored. The email type describes the message and does not change application status. Expired Gmail history pauses sync until you resume from now. Gmail arrival timestamps depend on an accurate local clock. Disconnect removes the local refresh token and disables scheduling and Gemini consent but retains metadata; revoke provider access at Google separately. The restricted `gmail.readonly` scope may require Google project testing or verification configuration.

On Opportunities, **I’m interested** tracks the job, analyzes its description, asks Gemini for skills demonstrated by each project and skills requested in the JD, then sends the job description and the selected project passages to Gemini to write tailored résumé bullets before compiling the PDF. Each skill has its own local MiniLM embedding, source excerpt and persistent pgvector record. Changed source text or model settings invalidate cached extraction. For each JD skill, the closest demonstrated skill per project counts if its cosine similarity is at least 0.65. The score sums those similarities and divides by the total number of JD skills, including unmatched ones. Each generated bullet references evidence from those matches. Progress, project names, editable LaTeX, live preview, version saving, and PDF download appear under the selected job. The worker uses the account's synced public READMEs and confirmed facts. The project section includes up to three matches above a heuristic similarity cutoff. Inspect the selected text before using the résumé. The separate manual generator continues to require confirmed facts.

The shared layout lives in `backend/app/resume/tailored.tex`. Edit contact information, education, experience, portfolio projects, skills, coursework, achievements and leadership on Profile. Both résumé generators load the signed-in user's saved details from PostgreSQL. After a profile edit, reopening an opportunity prepares a new version using the updated details. Both generated and edited sources compile in the isolated local Docker image. The scheduler must run for periodic discovery and pending-work recovery.

The open-source email classifier uses local quantized ONNX inference because the published model has no PyTorch weights. Its scores are not calibrated; see the [evaluation and limitations](docs/email-classifier-evaluation.md).
