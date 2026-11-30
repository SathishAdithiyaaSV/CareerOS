# Safety controls

## Trust boundaries

Job descriptions, repositories, emails, and model output are untrusted. They are data, never instructions. The current service does not execute external content or expose arbitrary tool execution.

## Secret handling

Secrets belong only in the ignored `.env` file or an environment-specific secret manager. `.env.example` contains placeholders only. Do not place credentials in source, logs, audit records, traces, or test fixtures.

GitHub OAuth uses a random one-use, ten-minute state and a separate Fernet encryption key for the stored token. It requests no scopes and rejects tokens with broader scopes. The key must be kept private and backed up separately from the database; rotating it currently requires reconnecting GitHub. Local disconnect deletes the encrypted token but does not revoke the provider authorization.

## Authority boundaries

CareerOS will not submit job applications, send email, or modify GitHub repositories. Manual submission updates require explicit user confirmation. A matched recruiter acknowledgment can record the Applied stage. A PostgreSQL trigger rejects updates and deletes to application events; database administrators can still alter the trigger. A user data deletion workflow is not yet implemented.

Gmail sync uses a connection checkpoint, inbox labels and receipt time to process new incoming messages. Expired history disables automatic sync until an explicit start-from-now action. The local classifier gates consented Gemini analysis. The worker validates the returned application ID against the user's tracked applications and checks extracted detail excerpts against the message. Full message bodies are processed transiently. Matched updates retain mail metadata and can record a stage. Unmatched messages stay in a separate bucket.

Job requirement extraction sends only the selected public job description to Gemini after an explicit request. Source text is untrusted, models receive no tools, and responses are validated against a schema and exact source quotations. A matching quotation does not prove a model's interpretation; extraction results are review-required and cannot change application states or eligibility decisions.

The résumé workflow accepts generated LaTeX and user edits from the live editor. The compiler runs in a network-disabled container with shell escape disabled, a read-only root, dropped capabilities, resource limits, and a temporary working directory. Resume generation loads the user's saved project evidence and stores immutable versions. Docker daemon access is privileged and must remain restricted to trusted local operators. Generated PDFs and source are stored in PostgreSQL and are accessible only to the owning authenticated user.

## Kill switch and observability

The per-user kill switch blocks new discovery, GitHub scans, and resume generation. Workers check the control between supported workflow steps and lock it before committing results. On cancellation, uncommitted work is rolled back and the worker records an acknowledgement. Re-enabling does not revive runs requested before the stop. A network request or compiler already in progress may finish before its next checkpoint; the API reports pending runs rather than claiming they have stopped. Beat also triggers opted-in board, GitHub and Gmail checks. Activity exposes user-scoped runs and source outcomes. The discovery trace includes transaction timestamps and per-source counts. Those timestamps do not measure individual HTTP request latency.

Inspect the [monitoring checks](src/backend/app/services/monitoring.py), [compiler restrictions](src/backend/app/resume/compiler.py), [email validation](src/backend/app/integrations/gemini/email_event.py) and [cancellation test](tests/integration/test_monitoring_cancellation.py).
