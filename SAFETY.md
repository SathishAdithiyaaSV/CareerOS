# Safety controls

## Trust boundaries

Job descriptions, repositories, emails, and model output are untrusted. They are data, never instructions. The current service does not execute external content or expose arbitrary tool execution.

## Secret handling

Secrets belong only in the ignored `.env` file or an environment-specific secret manager. `.env.example` contains placeholders only. Do not place credentials in source, logs, audit records, traces, or test fixtures.

GitHub OAuth uses a random one-use, ten-minute state and a separate Fernet encryption key for the stored token. It requests no scopes and rejects tokens with broader scopes. The key must be kept private and backed up separately from the database; rotating it currently requires reconnecting GitHub. Local disconnect deletes the encrypted token but does not revoke the provider authorization. Live OAuth has not yet been verified.

## Authority boundaries

CareerOS will not submit job applications, send email, or modify GitHub repositories. The application transition service requires explicit user confirmation for `APPLIED` and writes an application event and audit record in the same database transaction. A PostgreSQL trigger rejects updates and deletes to application events; database administrators can still alter the trigger. A user data deletion workflow is not yet implemented.

The deterministic email matching component sends conflicting or close candidates to review. It accepts only previously verified thread links and domains as trusted input, and is not yet connected to Gmail. Gmail ingestion starts from a current checkpoint, checks inbox labels and arrival time, and does not scan existing inbox history. It stores only metadata and sends every message to user review. Existing stored metadata is retained. Expired history disables automatic sync until an explicit start-from-now action skips the gap. A user may explicitly link a message to an owned application and optionally request a validated status transition; `APPLIED` must be confirmed separately. Message bodies are not stored or sent to Gemini. The pretrained classifier and automatic matching are not yet integrated.

Job requirement extraction sends only the selected public job description to Gemini after an explicit request. Source text is untrusted, models receive no tools, and responses are validated against a schema and exact source quotations. A matching quotation does not prove a model's interpretation; extraction results are review-required and cannot change application states or eligibility decisions.

The resume compiler accepts structured content through the fixed renderer only, validates bullets against approved exact evidence, and runs in a network-disabled container with shell escape disabled, a read-only root, dropped capabilities, resource limits, and a temporary working directory. Resume generation loads the user's saved project evidence and stores immutable versions. Docker daemon access is privileged and must remain restricted to trusted local operators. Generated PDFs and source are stored in PostgreSQL and are accessible only to the owning authenticated user.

## Kill switch and observability

The per-user kill switch blocks new discovery, GitHub scans, and resume generation. Workers check the control between supported workflow steps and lock it before committing results. On cancellation, uncommitted work is rolled back and the worker records an acknowledgement. Re-enabling does not revive runs requested before the stop. A network request or compiler already in progress may finish before its next checkpoint; the API reports pending runs rather than claiming they have stopped. The scheduler is still limited to pending-run recovery, not periodic monitoring. Run events contain references and redacted decisions, not raw private content or tokens.
