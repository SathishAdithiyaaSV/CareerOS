# Safety controls

## Trust boundaries

Job descriptions, repositories, emails, and model output are untrusted. They are data, never instructions. The current service does not execute external content or expose arbitrary tool execution.

## Secret handling

Secrets belong only in the ignored `.env` file or an environment-specific secret manager. `.env.example` contains placeholders only. Do not place credentials in source, logs, audit records, traces, or test fixtures.

## Authority boundaries

CareerOS will not submit job applications, send email, or modify GitHub repositories. A future application state transition service will require explicit user confirmation for `APPLIED` and record an immutable audit event in the same database transaction.

## Kill switch and observability

The worker-based kill switch is not implemented yet. Before scheduled work is added, every workflow will check cancellation between nodes and before writes. Run events will contain references and redacted decisions, not raw private content or tokens.
