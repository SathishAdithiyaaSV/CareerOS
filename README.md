# CareerOS

CareerOS is a local career workspace. It discovers public job openings, matches job skills to GitHub project evidence, prepares editable LaTeX résumés, and turns incoming recruiter emails into application timelines and calendar events.

## Watch a run

In the recorded run, a demo user clicked **Opportunities → Discover jobs** once. The local worker fetched four public sources and processed 110 postings. The dashboard displayed the result without further input. The count includes previously known postings updated during discovery. [Watch the 17-second recording](traces/discovery.mp4) · [Inspect the trigger, source events and result](traces/discovery.json)

## Run locally

Use Python 3.11+, Node.js 22+, npm, Make, and Docker with Compose. Run the commands from the repository root.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
python -m pip install -e '.[dev]'
npm ci --prefix src/frontend
cp .env.example .env
```

Set a fresh `SECRET_KEY` in `.env` using `openssl rand -hex 32`. For OAuth, generate `TOKEN_ENCRYPTION_KEY` with `python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'`. Keep this key stable across restarts. The example database and Redis URLs match the local Compose services.

```sh
make infra-up
make migrate
make compiler-image
```

Start each process in its own terminal from the repository root with the virtual environment activated.

| Command | Process |
| --- | --- |
| `make api` | FastAPI at http://localhost:8000/docs |
| `make worker` | Celery workflow execution |
| `make scheduler` | Scheduled sync and pending-run recovery |
| `make frontend` | Dashboard at http://localhost:5173 |

Register a local account, open **Opportunities**, and click **Discover jobs** to reproduce the demo. Public discovery needs network access and works without provider credentials. Open **Activity** to inspect runs. The authenticated `GET /api/v1/runs/{id}` endpoint includes ordered events.

## Connect your accounts

- **Projects and résumés.** Set the GitHub OAuth credentials and Gemini key in `.env`. Register `http://localhost:8000/api/auth/github/callback` as the GitHub callback. Connect GitHub from Projects and fill in Profile. **I’m interested** analyzes the job, ranks indexed project skills using local embeddings, drafts three evidence-linked bullets per selected project, and compiles an editable résumé. Open the inline editor to preview changes and download the PDF.
- **Email and calendar.** Set Google OAuth credentials, enable the Gmail API, and register `http://localhost:8000/api/auth/gmail/callback`. Connect Gmail and enable automatic matching on the Email page. If the OAuth app is in testing, authorize your account as a test user. The classifier runs locally. With consent, Gemini receives job-related messages and application candidates. Matched emails update the tracker. Confirmed interviews and OA dates appear in Calendar, including identifiable follow-up meeting links.

## Repository guide

| Path | Contents |
| --- | --- |
| [AGENT.md](AGENT.md) | Submission track, architecture, tools and workflow |
| [SAFETY.md](SAFETY.md) | Enforced controls, cancellation, permissions and audit limits |
| [.env.example](.env.example) | Environment variables and local defaults |
| [src/backend/app/](src/backend/app/) | API, workers, provider adapters and résumé compiler |
| [src/frontend/](src/frontend/) | React dashboard |
| [tests/](tests/) | Unit and opt-in integration tests, including [trap-pack results](tests/trap_pack/README.md) |
| [traces/](traces/) | Recorded demo and machine-readable run |
| [LICENSE](LICENSE) · [.agentware.toml](.agentware.toml) | MIT license and submission metadata |

Run `make test` for the default suite. To include database, CPU embedding and container-compiler checks, use the command in the trap-pack report. Run `npm run build --prefix src/frontend` to check the production dashboard build.

## Operational limits

Discovery samples the configured boards. Provider outages and job-page changes can produce partial results. GitHub scanning covers up to 500 owned public, active, non-fork repositories. Sparse READMEs can yield zero indexable skills. The résumé worker selects up to three projects and can include the nearest available evidence when few skills meet its similarity threshold. Review the resulting claims before submitting.

Gmail monitoring starts at connection time. Expired history requires a new starting point. Local classification can miss recruiter mail, model extraction can miss details, and ambiguous links can remain unattached. The database and compiler run locally, while enabled Gemini features send their inputs to Google. Application submission and email replies remain manual. [Classifier evaluation](docs/email-classifier-evaluation.md)

## Live monitoring

Open **Activity → Live monitor** during a workflow. It polls every two seconds and shows the selected run’s worker step, tool calls, decision reasons, Gemini requests, reported tokens, and estimated Gemini cost. Use the workflow selector to follow another queued, active or recent run. PostgreSQL holds terminal results and saved workflow events. Redis keeps the latest 100 live events per run and cumulative usage for seven days after the last update.

For the default Gemini 3.5 Flash-Lite model, the estimate applies standard paid-tier text rates to provider-reported input, cached input, and output including thinking. Requests with missing usage or unconfigured rates are shown as unpriced. Local compute, free-tier allowances and account billing adjustments are outside this estimate. [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing/)
