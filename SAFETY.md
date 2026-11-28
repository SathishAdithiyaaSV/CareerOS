# Safety controls

## Trust boundaries

Job descriptions, repositories, emails, and model output are untrusted. They are data, never instructions. The current service does not execute external content or expose arbitrary tool execution.

## Secret handling

Secrets belong only in the ignored `.env` file or an environment-specific secret manager. `.env.example` contains placeholders only. Do not place credentials in source, logs, audit records, traces, or test fixtures.

GitHub OAuth uses a random one-use, ten-minute state and a separate Fernet encryption key for the stored token. It requests no scopes and rejects tokens with broader scopes. The key must be kept private and backed up separately from the database; rotating it currently requires reconnecting GitHub. Local disconnect deletes the encrypted token but does not revoke the provider authorization. Live OAuth has not yet been verified.

## Authority boundaries

CareerOS will not submit job applications, send email, or modify GitHub repositories. The application transition service requires explicit user confirmation for `APPLIED` and writes an application event and audit record in the same database transaction. A PostgreSQL trigger rejects updates and deletes to application events; database administrators can still alter the trigger. A user data deletion workflow is not yet implemented.

The deterministic email matching component sends conflicting or close candidates to review. It accepts only previously verified thread links and domains as trusted input. It is not yet connected to Gmail, a review queue, or application updates.

The resume compiler accepts structured content through the fixed renderer only, validates bullets against approved exact evidence, and runs in a network-disabled container with shell escape disabled, a read-only root, dropped capabilities, resource limits, and a temporary working directory. Resume generation loads the user's saved project evidence and stores immutable versions. Docker daemon access is privileged and must remain restricted to trusted local operators. Generated PDFs and source are stored in PostgreSQL and are accessible only to the owning authenticated user.

## Kill switch and observability

The worker-based kill switch is not implemented yet. Before scheduled work is added, every workflow will check cancellation between nodes and before writes. Run events will contain references and redacted decisions, not raw private content or tokens.
