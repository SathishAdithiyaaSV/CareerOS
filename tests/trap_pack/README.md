# Trap-pack results

These are local regression checks from CareerOS. An organizer-supplied trap pack was unavailable in this checkout. The recorded result applies to the cases listed in [results.txt](results.txt).

| Risk exercised | Test files |
| --- | --- |
| Invalid job requirement evidence, malformed provider data, unsafe repository paths | [Job requirements](../unit/test_job_requirements.py), [GitHub client](../unit/test_github_client.py) |
| Invented résumé metrics, invalid bullet lengths and unsupported evidence | [Project bullets](../unit/test_tailored_projects.py) |
| Invalid email references, missing meeting links, separate rounds and follow-ups | [Email validation](../unit/test_email_event.py), [Calendar](../unit/test_calendar.py) |
| Duplicate delivery, classification and consent gates, unmatched messages | [Discovery](../integration/test_job_discovery_database.py), [Gmail sync](../integration/test_gmail_sync_database.py) |
| Stop requested during a fetch, isolated PDF compilation | [Cancellation](../integration/test_monitoring_cancellation.py), [Compiler](../integration/test_resume_compiler_container.py) |

## Reproduce

From the repository root, activate the virtual environment, start PostgreSQL and Redis, apply migrations and build the compiler image as described in the [README](../../README.md). Run the full suite with the local service checks enabled.

```sh
CAREEROS_INTEGRATION_TESTS=1 CAREEROS_MODEL_TESTS=1 CAREEROS_COMPILER_TESTS=1 python -m pytest -o addopts='' -q
```

The recorded full run passed 97 tests. Integration tests use migrated local PostgreSQL, the local model cache and the container compiler where enabled. Provider responses in the Gmail worker tests are fixtures. The separate [discovery trace](../../traces/discovery.json) records a live provider run.

To replay just the recorded trap-pack selection in Bash:

```sh
CAREEROS_INTEGRATION_TESTS=1 CAREEROS_COMPILER_TESTS=1 python -m pytest -o addopts='' -v \
  tests/unit/test_{job_requirements,github_client,tailored_projects,email_event,calendar}.py \
  tests/integration/test_{job_discovery_database,monitoring_cancellation,resume_compiler_container,gmail_sync_database}.py
```
