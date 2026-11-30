# CareerOS agent

**Track:** autonomous-agents. The recorded workflow is job discovery. A user triggers it once, then a Celery worker fetches the configured career sources, upserts jobs, and records outcomes in PostgreSQL. [Run trace](traces/discovery.json)

## Runtime

| Component | Responsibility |
| --- | --- |
| [FastAPI routes](src/backend/app/api/) | Authenticate users, authorize access, persist run requests and enqueue tasks |
| [Celery workers and Beat](src/backend/app/workers/) | Execute workflows, recover pending work and schedule opted-in checks |
| [Services](src/backend/app/services/) | Apply cancellation checks, rank skills with pgvector and validate workflow decisions |
| [Provider integrations](src/backend/app/integrations/) | Read public boards, GitHub repositories and consented Gmail messages; run Gemini extraction and local embedding inference |
| [Résumé renderer and compiler](src/backend/app/resume/) | Render saved profile data and project evidence, compile PDF in Docker and store versioned output |
| [Dashboard](src/frontend/src/) | Trigger work, show progress and expose editable profile, résumé, tracker and calendar views |

PostgreSQL holds runs, events, user data and 384-dimensional skill vectors. Redis carries task messages. The API, worker and scheduler read configuration from the repository-root environment. The Python package name is `app`.

## Workflow and permissions

- Discovery reads public career boards and writes postings keyed by source and external ID. Each source produces a completion or failure event. Partial success is visible in the terminal run status.
- Connecting GitHub queues a scan of owned public repositories. Gemini extracts demonstrated skills from bounded project evidence, including READMEs. Local MiniLM embeds each skill. The cache fingerprint includes source text and model identity.
- Clicking **I’m interested** tracks the role and starts a preparation run. The worker extracts JD skills, ranks project evidence by skill coverage and proximity, requests grounded bullets from Gemini, then builds the PDF. Profile edits are included when preparing a new version.
- Gmail uses a read-only OAuth connection. A local classifier gates cloud analysis. With consent, Gemini extracts an email event, candidate application ID, supporting details and calendar actions. Code validates IDs, evidence and URLs before saving. Calendar reconciles stored updates by application, thread, round and date.
- The user can override stages manually, untrack applications, manage integrations and stop monitoring. The worker has access to the local Docker daemon for résumé compilation. See [SAFETY.md](SAFETY.md) for enforcement and limits.
