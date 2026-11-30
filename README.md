# CareerOS

CareerOS is a locally run career workspace. It discovers public job listings, indexes skill evidence from connected GitHub repositories, ranks projects against job descriptions, compiles editable LaTeX résumés, and tracks application updates from newly arriving Gmail messages.

The API, PostgreSQL database, Redis, workers, scheduler, local embedding model, email classifier, and résumé compiler all run on your machine. Gemini is an optional cloud service for selected extraction and writing tasks. GitHub and Google are contacted only after you connect the corresponding account.

## Contents

- [Architecture](#architecture)
- [Requirements](#requirements)
- [Quick start](#quick-start)
- [Environment setup](#environment-setup)
- [Optional provider setup](#optional-provider-setup)
- [Run and stop CareerOS](#run-and-stop-careeros)
- [Main workflows](#main-workflows)
- [Live monitoring and audit journal](#live-monitoring-and-audit-journal)
- [API and repository map](#api-and-repository-map)
- [Tests and troubleshooting](#tests-and-troubleshooting)
- [Privacy, permissions, and limits](#privacy-permissions-and-limits)

## Architecture

```mermaid
flowchart LR
  Browser[React + Vite dashboard] -->|JWT / JSON| API[FastAPI]
  API --> DB[(PostgreSQL + pgvector)]
  API --> Redis[(Redis task broker + live telemetry)]
  API -->|enqueue| Worker[Celery worker]
  Beat[Celery Beat scheduler] --> Redis
  Worker --> DB
  Worker --> Redis
  Worker -->|public listings| Boards[Career boards]
  Worker -->|OAuth read-only| GitHub[GitHub API]
  Worker -->|new Gmail history only| Gmail[Gmail API]
  Worker -->|consented, selected text| Gemini[Gemini API]
  Worker -->|CPU inference| Local[MiniLM embeddings + ONNX email classifier]
  Worker -->|network-disabled container| Compiler[LaTeX PDF compiler]
```

### Components and data flow

| Component | Role | Stores or handles |
| --- | --- | --- |
| React, TypeScript, Vite (`src/frontend`) | Dashboard, live progress, editable profile and résumé, applications and calendar | Browser state; API access token in browser storage |
| FastAPI (`src/backend/app/api`) | Auth, validation, user-scoped API, enqueue background workflows | API requests and responses |
| PostgreSQL 16 with pgvector | System of record and semantic index | Users, profile, jobs, projects, evidence, vectors, runs, applications, emails metadata, calendar items, résumé versions, journal |
| Redis 7 | Celery broker and transient live monitor | Queued tasks; recent per-run telemetry (up to 100 entries, seven-day expiry) |
| Celery worker | Performs discovery, GitHub scan, Gmail sync, project analysis/matching, résumé preparation | Provider calls and DB updates; run status/events |
| Celery Beat | Periodic opted-in source sync and pending-run recovery | Schedules work; no user content |
| Sentence Transformers MiniLM | CPU-only embeddings for project/JD skill matching | Vectors persisted in PostgreSQL, 384 dimensions |
| ONNX email classifier | Local first-pass classification of incoming mail | Message text is processed transiently; only eligible job-related mail proceeds to optional Gemini analysis |
| Gemini | Optional structured extraction and résumé bullet drafting | Receives only text required for the opted-in workflow; never receives credentials |
| Résumé compiler | Builds PDF from rendered LaTeX in a restricted local Docker container | Résumé TeX/PDF stored as user-owned versioned records |

The browser calls authenticated `/api/v1/...` routes. Routes persist a run and enqueue it; the worker executes it and stores results in PostgreSQL. The UI polls the live-monitor route for short-lived progress and reads the durable run record for completed outcomes. PostgreSQL is authoritative; Redis telemetry can expire without removing saved run and journal records.

## Requirements

- Linux, macOS, or Windows with WSL2; commands below assume Bash.
- Python 3.11 or newer.
- Node.js 22 or newer and npm.
- Docker Engine/Desktop with Compose plugin, with permission to build and run containers.
- Make, Git, and OpenSSL.
- Network access for package/model downloads and whichever external integrations you enable.
- For local model inference, allow disk space for CPU PyTorch and the Hugging Face model cache. The first model use downloads model files.

The resume compiler uses Docker. The Docker daemon is a privileged local dependency; keep access limited to trusted users.

## Quick start

Run commands from the repository root. Do not commit `.env` or copy credentials into source files.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
# Install CPU-only PyTorch first to avoid downloading GPU builds.
python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
python -m pip install -e '.[dev]'
npm ci --prefix src/frontend
cp .env.example .env
```

Edit `.env` as described in [Environment setup](#environment-setup). Then start local services, apply migrations, and build the compiler image:

```sh
make infra-up
make migrate
make compiler-image
```

Start each process in its own terminal. Activate `.venv` in terminals that run Python commands.

```sh
make api
make worker
make scheduler
make frontend
```

Open <http://localhost:5173>, register a local account, and use the dashboard. API documentation is at <http://localhost:8000/docs>; readiness is at <http://localhost:8000/api/v1/ready>.

## Environment setup

All server configuration is read from environment variables, with `.env` loaded from the repository root. `.env.example` contains local defaults and blank provider credentials. The app will not load or display values from the real `.env` file in this guide.

### Required local secrets

Generate a new application signing secret and Fernet key; put the resulting values into `.env`:

```sh
openssl rand -hex 32
python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'
```

Set these as `SECRET_KEY` and `TOKEN_ENCRYPTION_KEY` respectively. Keep both private. Keep the token encryption key stable and back it up securely: changing it prevents decrypting stored provider tokens, so those accounts must be connected again. These commands print keys into the terminal; do not paste their output into chat, commits, logs, or screenshots.

### Variable reference

| Variable | Default in `.env.example` | Required / purpose |
| --- | --- | --- |
| `DATABASE_URL` | `postgresql+psycopg://careeros:careeros@localhost:5433/careeros` | PostgreSQL connection for API, worker, migrations. Change if using another local port/database. |
| `POSTGRES_PORT` | `5433` | Host port for the Compose PostgreSQL container. Must match the port in `DATABASE_URL`. |
| `REDIS_URL` | `redis://localhost:6379/0` | Local Redis broker and live telemetry. |
| `APP_ENV` | `development` | Runtime environment label. |
| `LOG_LEVEL` | `INFO` | Python log level. |
| `SECRET_KEY` | placeholder | Required, at least 32 characters; signs local authentication tokens. Generate a random value. |
| `TOKEN_ENCRYPTION_KEY` | placeholder | Fernet key for provider tokens stored in the database. Generate as shown above. |
| `CORS_ORIGINS` | `http://localhost:5173` | Comma-separated frontend origins permitted by the API. |
| `GEMINI_API_KEY` | blank | Optional Gemini access. Needed for cloud skill extraction, job analysis, email details, and tailored bullet drafting. Keep blank to disable these calls. |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Gemini model name. Ensure the selected model is enabled for your key. |
| `EMBEDDING_MODEL` | `sentence-transformers/all-MiniLM-L6-v2` | Local CPU embedding model. The currently supported model is this MiniLM model. |
| `EMBEDDING_DIMENSION` | `384` | Must remain 384 for the configured model and pgvector schema. |
| `GITHUB_CLIENT_ID` | blank | Optional GitHub OAuth application ID. |
| `GITHUB_CLIENT_SECRET` | blank | Optional GitHub OAuth secret. |
| `GITHUB_REDIRECT_URI` | `http://localhost:8000/api/auth/github/callback` | Must exactly match the callback registered with GitHub. |
| `GOOGLE_CLIENT_ID` | blank | Optional Google OAuth client ID for Gmail. |
| `GOOGLE_CLIENT_SECRET` | blank | Optional Google OAuth client secret. |
| `GOOGLE_REDIRECT_URI` | `http://localhost:8000/api/auth/gmail/callback` | Must exactly match the redirect URI registered in Google Cloud. |
| `EMAIL_CLASSIFIER_MODEL_ID` | `mattohan/job-tracker-email-classifier` | Hugging Face model used locally for the email gate. The supported configured model is pinned in code. |
| `EMAIL_CLASSIFIER_RUNTIME` | `onnx` | Local ONNX Runtime backend. |

To use a different host port for PostgreSQL, set (for example) `POSTGRES_PORT=5434` and change the port in `DATABASE_URL` to `5434` too, then recreate the service with `docker compose up -d postgres`.

## Optional provider setup

### Gemini

Create a Gemini API key in the Google AI developer console and set `GEMINI_API_KEY` in `.env`. Gemini is not required to run the API or explore local UI functions. It is used only by workflows that need cloud extraction or generated wording. Do not enable cloud analysis if you do not want selected job, project, or eligible email text sent to Google.

### GitHub OAuth

Create a GitHub OAuth App for local development. Set its callback URL to exactly:

```text
http://localhost:8000/api/auth/github/callback
```

Set the app's client ID and secret in `.env` as `GITHUB_CLIENT_ID` and `GITHUB_CLIENT_SECRET`. Restart the API after changing `.env`. Connect GitHub in CareerOS. The app requests read-only access to public repository data; it does not write to repositories. A successful connection queues the repository scan and project-skill indexing.

### Gmail OAuth

Create/configure a Google OAuth client and enable the Gmail API in its Google Cloud project. Add this exact authorized redirect URI:

```text
http://localhost:8000/api/auth/gmail/callback
```

Put its client ID and secret in `.env` as `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`, then restart the API. Grant the requested read-only Gmail scope. If the OAuth consent screen is in Testing mode, add the account you will use as a test user. Connect Gmail, enable automatic sync and cloud analysis only as desired, and use **Start from now** to establish an incoming-mail checkpoint. Monitoring processes new incoming messages after that checkpoint; it does not import the existing inbox. If Gmail expires its history checkpoint, automatic sync pauses until you explicitly start from now again.

## Run and stop CareerOS

| Command | Function |
| --- | --- |
| `make infra-up` | Start PostgreSQL + pgvector and Redis in Docker Compose. |
| `make infra-down` | Stop the local containers; database data remains in the named Docker volume. |
| `make migrate` | Apply Alembic schema migrations to the configured PostgreSQL database. Run after updates. |
| `make api` | Run the FastAPI development server with reload at port 8000. |
| `make worker` | Run the Celery worker that executes queued workflows. |
| `make scheduler` | Run Celery Beat for periodic monitoring and pending-run recovery. |
| `make frontend` | Run Vite at port 5173. |
| `make compiler-image` | Build the local restricted résumé compiler image. |
| `make test` | Run the default Python test suite. |

Stop the API, worker, scheduler, and frontend with `Ctrl-C` in their terminals. Stop containers with `make infra-down`. To also remove the local database volume and all stored CareerOS data, run `docker compose down -v`; this is destructive.

## Main workflows

### Discover and track jobs

Use **Opportunities → Discover jobs** to enqueue a public board scan. Configured public sources include supported Greenhouse, Lever, and Ashby career pages, including selected company boards. Discovery stores/upserts listings locally. A public job URL can also be added for tracking. Selecting **I’m interested** creates an application and queues preparation.

### GitHub project intelligence and résumé preparation

When GitHub is connected, CareerOS scans owned public repositories, reads bounded project evidence such as README files, asks Gemini to extract demonstrated skills when configured, embeds those skills locally, and persists vectors in pgvector. Projects are ranked against the skills extracted from a job description by semantic proximity and coverage. The interested-job workflow selects up to three relevant projects, drafts up to three short bullets per project grounded in confirmed evidence, then renders and compiles the résumé. Add/confirm evidence and complete contact, education, and experience in **Profile** first. Review the live LaTeX editor and PDF before using or downloading the résumé; generated claims still require human review.

### Incoming email, application stages, and calendar

Gmail sync starts from an explicit connection checkpoint and reads incoming message changes after that point. The Hugging Face classifier runs locally first. Non-job mail is ignored by the application workflow. If the local classifier marks a message job-related and cloud analysis consent is enabled, Gemini receives the eligible message text plus tracked application candidates and returns structured classification/details. CareerOS validates the response and links it to a tracked application or keeps it in the unmatched review bucket. Extracted stage, date/time, round, and meeting/OA links can update the application timeline and calendar. Users can also update stages manually; those controls are labeled in the UI. Email replies and job submissions remain manual.

### Calendar

Calendar items are derived from validated interview/OA scheduling details in eligible email and can be reviewed in the local Calendar page. This is CareerOS's local calendar view; it does not create Google Calendar events.

## Live monitoring and audit journal

**Activity → Live monitor** follows queued and active runs, shows the current worker step, tool events, decision reasons, and provider-reported Gemini token counts with an estimated cost where the model rate is configured. Live status is polled from Redis and kept briefly; task results and ordered workflow events are stored in PostgreSQL.

The **Audit replay** panel presents the append-only run journal in order and can download its JSON. The journal records run creation and state transitions through a PostgreSQL trigger, plus safe worker progress facts. It deliberately omits email contents, OAuth tokens, request headers, provider URLs, and response bodies. Replay is an inspection/playback of recorded facts; it does not re-execute a workflow or repeat provider side effects. Earlier runs without a journal are identified as such. Application history has separate database immutability controls documented in [SAFETY.md](SAFETY.md).

For Gemini cost estimates, CareerOS uses provider-reported usage and configured standard text rates for the default model. Estimates can be absent if provider usage/rates are unavailable; local compute and account-level billing adjustments are not included. See [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing/).

## API and repository map

Interactive API docs: <http://localhost:8000/docs>. The API uses local account registration/login and bearer tokens; the OAuth callbacks are provider-specific routes.

| Path | Contents |
| --- | --- |
| `src/backend/app/api/` | REST routes for auth, profile, jobs, projects, applications, email, calendar, résumé versions, live monitor and run journal |
| `src/backend/app/services/` | Discovery, matching, email classification/matching, monitoring controls, live telemetry, and audit journal |
| `src/backend/app/integrations/` | Career sources, GitHub/Gmail OAuth clients, Gemini clients, Greenhouse, and local embeddings |
| `src/backend/app/workers/` | Celery tasks and periodic schedules |
| `src/backend/app/db/` | SQLAlchemy models, engine, and session setup |
| `src/backend/app/resume/` | Evidence validation, LaTeX rendering, content and PDF compilation |
| `src/frontend/src/` | React UI: landing page, opportunities, projects, profile, application tracker, email, calendar, live monitor and replay |
| `alembic/versions/` | Ordered database migrations |
| `infra/docker/resume.Dockerfile` | Network-restricted LaTeX compiler image |
| `tests/` | Unit tests and opt-in PostgreSQL/model/container checks |
| `traces/` | Recorded job-discovery demonstration and machine-readable trace |
| `AGENT.md` | Concise workflow architecture and operating assumptions |
| `SAFETY.md` | Trust boundaries, permissions, kill switch, and safety limitations |
| `docs/email-classifier-evaluation.md` | Classifier evaluation notes |

The core endpoints are under `/api/v1`: `/auth`, `/profile`, `/jobs`, `/projects`, `/applications`, `/runs`, `/calendar`, `/resumes`, `/monitoring`, and `/email`. GitHub and Gmail OAuth callback endpoints are under `/api/auth/...` as listed above. Use `/api/v1/health` for process health and `/api/v1/ready` for database readiness.

## Tests and troubleshooting

Run unit/default tests:

```sh
make test
```

Opt-in checks require the matching local services. Start PostgreSQL and Redis, migrate the database, build the compiler image, and allow the first model download as needed. The full local integration command is:

```sh
CAREEROS_INTEGRATION_TESTS=1 CAREEROS_MODEL_TESTS=1 CAREEROS_COMPILER_TESTS=1 \
  python -m pytest -o addopts='' -q
```

Production frontend build:

```sh
npm run build --prefix src/frontend
```

Common fixes:

- **Database connection refused:** run `make infra-up`; confirm `POSTGRES_PORT` matches `DATABASE_URL`.
- **pgvector or missing table errors:** activate `.venv`, run `make migrate`, and check the configured database.
- **Work stays pending:** make sure Redis, `make worker`, and `make scheduler` are running; inspect their terminal output.
- **OAuth redirect mismatch:** compare the provider's callback URI character-for-character with the values in the [Optional provider setup](#optional-provider-setup) section; restart the API after `.env` changes.
- **Google `access_denied`:** when the consent screen is in Testing, add the signing-in Google account under test users and confirm Gmail API is enabled.
- **No Gmail items appear:** confirm the start-from-now checkpoint, automatic sync setting, read-only Gmail authorization, worker/Beat status, and classifier result. A checkpoint that has expired needs a new explicit start-from-now action.
- **Project matching fails:** connect and scan GitHub, ensure project evidence was indexed, check that the local MiniLM model can download/load, and verify Gemini only if extraction/drafting needs it.
- **Résumé PDF fails:** build the image with `make compiler-image`, make sure Docker is running, and inspect worker logs. User-edited LaTeX is compiled in the restricted container.
- **Cloud-assisted actions fail:** set a valid `GEMINI_API_KEY` and inspect the worker error; local discovery and local embedding inference do not require Gemini.

The default unit suite does not call live provider APIs. Integration tests use local PostgreSQL and fixtures unless a specific test says otherwise. See [trap-pack coverage and reproduction notes](tests/trap_pack/README.md) and [classifier evaluation](docs/email-classifier-evaluation.md).

## Privacy, permissions, and limits

- `.env` is ignored by Git. Keep OAuth and AI credentials out of source, logs, traces, and screenshots.
- GitHub integration reads public repositories. Gmail integration uses read-only access and processes messages arriving after the checkpoint.
- The local classifier is a gate, not a guarantee; false negatives can miss recruiter messages. Review unmatched email and generated application details.
- With cloud analysis enabled, selected job, repository-derived, or eligible email text may be sent to Gemini. Do not enable it unless that data flow is acceptable.
- Gemini extraction and résumé text can be wrong. Confirm application matches, dates, generated claims, and the final résumé.
- Job discovery samples supported public boards and can return partial results when sources fail or change their pages.
- GitHub scanning is limited to supported public owned repositories and bounded evidence; sparse READMEs may not yield useful skills.
- CareerOS does not submit job applications, send email, alter GitHub repositories, or create Google Calendar events.
- Local Docker access is privileged. The compiler runs with restrictions, but Docker daemon access itself should be limited to trusted operators.
- Automated deletion of all account data is not yet implemented. See [SAFETY.md](SAFETY.md) for additional enforcement details.

## License

MIT. See [LICENSE](LICENSE).
