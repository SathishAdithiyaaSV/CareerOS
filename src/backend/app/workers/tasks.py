from uuid import UUID
from datetime import UTC, datetime, timedelta
import hashlib

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from cryptography.fernet import Fernet

from app.core.config import get_settings
from app.db.models import AgentRun, AgentRunEvent, Application, AuditEvent, EmailAccount, EmailApplicationLink, EmailMessage, GitHubConnection, Job, JobEmbedding, JobExtraction, MonitoringControl, Project, ProjectEmbedding, ProjectEvidence, Repository, ResumeVersion, User
from app.services.live_monitor import emit
from app.db.session import SessionLocal
from app.services.skill_matching import DRAFT_FORMAT, rank_projects, index_skills, project_source
from app.services.job_discovery import discover_sources
from app.workers.celery_app import celery_app
from app.resume.compiler import compile_source
from app.resume.tailored import render_tailored, profile_snapshot, profile_hash
from app.resume.claim_validator import validate_claims
from app.resume.content import ResumeBullet, ResumeContent, ResumeProject
from app.integrations.github.client import GitHubClient, GitHubAuthorizationExpired
from app.services.monitoring import WorkCancelled, acknowledge_cancellation, checkpoint
from app.integrations.gemini.job_requirements import extract_requirements
from app.integrations.gemini.job_requirements import description_text
from app.integrations.local_embeddings import MODEL_KEY, embed_texts
from app.integrations.gemini.project_profile import extract_project_suggestions
from app.integrations.gmail.client import GmailClient, HistoryExpired, InvalidCredential
from app.services.run_journal import workflow


def _claim_run(db, run, first_step: str) -> bool:
    """Atomically claim a queued run and release DB locks before audit/provider I/O."""
    now = datetime.now(UTC)
    claimed = db.execute(
        update(AgentRun)
        .where(AgentRun.id == run.id, AgentRun.status == "PENDING")
        .values(status="RUNNING", started_at=now, current_node=first_step)
        .returning(AgentRun.id)
    ).scalar_one_or_none()
    db.commit()
    if claimed is None:
        return False
    db.refresh(run)
    return True


@celery_app.task(name="careeros.discover_jobs")
@workflow
def discover_jobs_task(run_id: str) -> None:
    with SessionLocal() as db:
        run = db.get(AgentRun, UUID(run_id))
        if run is None or run.status != "PENDING":
            return
        try:
            checkpoint(db, run)
            if not _claim_run(db, run, "Discovering job sources"):
                return
            emit("Step", "Workflow started", "Fetch current openings from the requested sources.")
            discover_sources(db, run, run.input["board_tokens"])
        except WorkCancelled:
            acknowledge_cancellation(db, UUID(run_id))
        except Exception:
            db.rollback()
            run = db.get(AgentRun, UUID(run_id))
            run.status = "FAILED"
            run.error = "Job discovery failed; inspect worker logs"
            db.commit()
            raise


@celery_app.task(name="careeros.generate_resume")
@workflow
def generate_resume_task(run_id: str) -> None:
    with SessionLocal() as db:
        run = db.get(AgentRun, UUID(run_id))
        if run is None or run.status != "PENDING":
            return
        try:
            checkpoint(db, run)
            if not _claim_run(db, run, "compile_resume"):
                return
            emit("Step", "Workflow started", "Load confirmed evidence and prepare a new résumé version.")
            run.started_at = datetime.now(UTC)
            run.current_node = "compile_resume"
            user = db.scalar(select(User).where(User.id == run.user_id).with_for_update())
            if not user or not user.name:
                raise ValueError("Add a name to your account before generating a resume")
            job_id = UUID(run.input["job_id"])
            project_ids = [UUID(value) for value in run.input["project_ids"]]
            projects = db.scalars(select(Project).where(Project.user_id == user.id, Project.id.in_(project_ids))).all()
            if len(projects) != len(project_ids):
                raise ValueError("A selected project is no longer available")
            by_id = {project.id: project for project in projects}
            approved = {}
            resume_projects = []
            for project_id in project_ids:
                project = by_id[project_id]
                facts = db.scalars(select(ProjectEvidence).where(ProjectEvidence.project_id == project.id, ProjectEvidence.source == "user_confirmed").order_by(ProjectEvidence.created_at, ProjectEvidence.id).limit(10)).all()
                if not facts:
                    raise ValueError("Each selected project needs confirmed evidence")
                approved.update({str(fact.id): fact.text for fact in facts})
                resume_projects.append(ResumeProject(title=project.title, bullets=[ResumeBullet(text=fact.text, evidence_refs=[str(fact.id)]) for fact in facts]))
            content = ResumeContent(name=user.name, projects=resume_projects)
            errors = validate_claims(content, approved)
            if errors:
                raise ValueError("; ".join(errors))
            tex = render_tailored(profile_snapshot(db, user), [p.model_dump() for p in content.projects])
            pdf = compile_source(tex)
            checkpoint(db, run, lock=True)
            version = (db.scalar(select(func.max(ResumeVersion.version)).where(ResumeVersion.user_id == user.id, ResumeVersion.job_id == job_id)) or 0) + 1
            resume = ResumeVersion(user_id=user.id, job_id=job_id, version=version, tex=tex, pdf=pdf, checksum=hashlib.sha256(pdf).hexdigest(), content=content.model_dump())
            db.add(resume)
            db.flush()
            db.add(AgentRunEvent(agent_run_id=run.id, sequence_number=1, event_type="resume_created", payload={"resume_id": str(resume.id), "version": version}))
            db.add(AuditEvent(user_id=user.id, agent_run_id=run.id, action="resume.created", resource_type="resume", resource_id=str(resume.id), details={"job_id": str(job_id), "version": version}))
            run.status = "COMPLETED"
            run.current_node = "complete"
            run.completed_at = datetime.now(UTC)
            run.output = {"resume_id": str(resume.id), "version": version}
            db.commit()
        except WorkCancelled:
            acknowledge_cancellation(db, UUID(run_id))
        except Exception as error:
            db.rollback()
            run = db.get(AgentRun, UUID(run_id))
            if run:
                run.status = "FAILED"
                run.completed_at = datetime.now(UTC)
                run.error = str(error) if isinstance(error, ValueError) else "Resume generation failed; check worker and compiler"
                db.commit()
            raise


@celery_app.task(name="careeros.scan_github")
@workflow
def scan_github_task(run_id: str) -> None:
    with SessionLocal() as db:
        run = db.get(AgentRun, UUID(run_id))
        if run is None or run.status != "PENDING":
            return
        client = None
        try:
            checkpoint(db, run)
            if not _claim_run(db, run, "scan_repositories"):
                return
            emit("Step", "Workflow started", "Refresh the repository inventory and skill evidence.")
            connection = db.scalar(select(GitHubConnection).where(GitHubConnection.user_id == run.user_id).with_for_update())
            if not connection:
                raise ValueError("GitHub is not connected")
            if (run.input or {}).get("github_user_id", connection.github_user_id) != connection.github_user_id:
                raise WorkCancelled()
            token = Fernet(get_settings().token_encryption_key.encode()).decrypt(connection.encrypted_token.encode()).decode()
            client = GitHubClient(token=token)
            emit("Tool", "GitHub", "List eligible owned public repositories.")
            repositories, truncated = client.list_owned_public_repositories(connection.github_user_id)
            run.started_at = datetime.now(UTC)
            run.current_node = "scan_repositories"
            succeeded = failed = indexed = index_failed = 0
            for sequence, repository in enumerate(repositories, start=1):
                checkpoint(db, run)
                try:
                    emit("Tool", "GitHub README", f"Read project evidence for repository {sequence} of {len(repositories)}.")
                    evidence = client.fetch_evidence(repository.owner, repository.name)
                    if evidence.full_name.casefold() != f"{repository.owner}/{repository.name}".casefold():
                        raise ValueError("Repository identity changed during scan")
                    values = dict(user_id=run.user_id, github_repo_id=repository.github_id,
                                  full_name=evidence.full_name, description=evidence.description,
                                  default_branch=evidence.default_branch, readme_path=evidence.readme_path,
                                  readme_sha=evidence.readme_sha, readme_text=evidence.readme_text,
                                  last_scanned_at=datetime.now(UTC))
                    statement = insert(Repository).values(**values)
                    with db.begin_nested():
                        repository_id = db.execute(statement.on_conflict_do_update(index_elements=[Repository.user_id, Repository.github_repo_id], set_={key: getattr(statement.excluded, key) for key in values if key not in {"user_id", "github_repo_id"}}).returning(Repository.id)).scalar_one()
                        project_statement = insert(Project).values(user_id=run.user_id, repository_id=repository_id,
                            title=repository.name[:200], description=evidence.description)
                        db.execute(project_statement.on_conflict_do_nothing(index_elements=[Project.repository_id]))
                    succeeded += 1
                    # Keep the fetched repository even if Gemini is temporarily unavailable.
                    checkpoint(db, run)
                    try:
                        with db.begin_nested():
                            project = db.scalar(select(Project).where(Project.repository_id == repository_id,
                                                                      Project.user_id == run.user_id))
                            repo = db.get(Repository, repository_id, populate_existing=True)
                            source = project_source(db, project, repo)
                            index_skills(db, "project", project.id, source, embed_texts)
                        indexed += 1
                        event_type = "repository_skills_indexed"
                    except Exception:
                        index_failed += 1
                        event_type = "repository_skill_index_failed"
                except WorkCancelled:
                    raise
                except Exception:
                    failed += 1
                    event_type = "repository_failed"
                db.add(AgentRunEvent(agent_run_id=run.id, sequence_number=sequence, event_type=event_type,
                                     payload={"github_repo_id": repository.github_id}))
            run.status = "COMPLETED_WITH_ERRORS" if failed or index_failed else "COMPLETED"
            run.completed_at = datetime.now(UTC)
            run.current_node = "complete"
            run.output = {"scanned": succeeded, "failed": failed, "indexed": indexed, "index_failed": index_failed, "truncated": truncated}
            checkpoint(db, run, lock=True)
            db.add(AuditEvent(user_id=run.user_id, agent_run_id=run.id, action="github.scan_completed", resource_type="github_connection", resource_id=None, details=run.output))
            db.commit()
        except WorkCancelled:
            acknowledge_cancellation(db, UUID(run_id))
        except Exception as exc:
            db.rollback()
            run = db.get(AgentRun, UUID(run_id))
            if run:
                run.status = "FAILED"
                run.completed_at = datetime.now(UTC)
                run.error = (str(exc) if isinstance(exc, GitHubAuthorizationExpired) else
                             "GitHub scan failed; check connection and provider access")
                db.commit()
            raise
        finally:
            if client:
                client.close()


@celery_app.task(name="careeros.extract_job_requirements")
@workflow
def extract_job_requirements_task(run_id: str) -> None:
    with SessionLocal() as db:
        run = db.get(AgentRun, UUID(run_id))
        if run is None or run.status != "PENDING":
            return
        try:
            checkpoint(db, run)
            if not _claim_run(db, run, "extract_requirements"):
                return
            emit("Step", "Workflow started", "Analyze the requested job description.")
            job = db.get(Job, UUID(run.input["job_id"]))
            if job is None or not job.description:
                raise ValueError("Job description is unavailable")
            source_hash = job.content_hash
            run.started_at = datetime.now(UTC)
            run.current_node = "extract_requirements"
            result = extract_requirements(job.description)
            checkpoint(db, run, lock=True)
            model = get_settings().gemini_model
            record = JobExtraction(user_id=run.user_id, job_id=job.id, run_id=run.id,
                                   source_hash=source_hash, model=model, requirements=result.model_dump())
            db.add(record)
            db.flush()
            db.add(AgentRunEvent(agent_run_id=run.id, sequence_number=1, event_type="requirements_extracted", payload={"model": model, "job_id": str(job.id), "count": len(result.requirements), "review_required": True}))
            run.status = "COMPLETED"
            run.current_node = "complete"
            run.completed_at = datetime.now(UTC)
            run.output = {"extraction_id": str(record.id), "review_required": True}
            db.commit()
        except WorkCancelled:
            acknowledge_cancellation(db, UUID(run_id))
        except Exception:
            db.rollback()
            run = db.get(AgentRun, UUID(run_id))
            if run:
                run.status = "FAILED"
                run.completed_at = datetime.now(UTC)
                run.error = "Job extraction failed; check the job description and Gemini configuration"
                db.commit()



@celery_app.task(name="careeros.recover_pending_discovery")
def recover_pending_discovery() -> int:
    """Republish older pending runs after a failed API-to-broker handoff.

    Duplicate delivery is safe: workers lock each run and check its status.
    """
    cutoff = datetime.now(UTC) - timedelta(minutes=2)
    with SessionLocal() as db:
        runs = list(db.execute(select(AgentRun.id, AgentRun.workflow_type).where(
            AgentRun.workflow_type.in_(["job_discovery", "resume_generation", "github_scan", "job_requirements", "project_matching", "project_analysis", "gmail_sync", "opportunity_prep"]), AgentRun.status == "PENDING",
            AgentRun.created_at < cutoff,
        ).limit(100)))
    for run_id, workflow in runs:
        {"job_discovery": discover_jobs_task, "resume_generation": generate_resume_task, "github_scan": scan_github_task, "job_requirements": extract_job_requirements_task, "project_matching": match_projects_task, "project_analysis": analyze_project_task, "gmail_sync": sync_gmail_task, "opportunity_prep": prepare_opportunity}[workflow].delay(str(run_id))
    return len(runs)


@celery_app.task(name="careeros.match_projects")
@workflow
def match_projects_task(run_id: str) -> None:
    with SessionLocal() as db:
        run = db.get(AgentRun, UUID(run_id))
        if run is None or run.status != "PENDING":
            return
        try:
            checkpoint(db, run)
            if not _claim_run(db, run, "match_projects"):
                return
            emit("Step", "Workflow started", "Rank project evidence against the role.")
            job = db.get(Job, UUID(run.input["job_id"]))
            if job is None or not job.description:
                raise ValueError("Job description unavailable")
            job_text = description_text(job.description)
            results = rank_projects(db, run.user_id, job, job_text, embed_texts, lambda: checkpoint(db, run), SessionLocal)
            checkpoint(db, run, lock=True)
            run.status, run.current_node, run.completed_at = "COMPLETED", "complete", datetime.now(UTC)
            run.output = {"model": MODEL_KEY, "job_content_hash": job.content_hash, "projects": results, "note": "Similarity ranks projects; it is not proof of skills or eligibility."}
            db.add(AgentRunEvent(agent_run_id=run.id, sequence_number=1, event_type="local_project_ranking", payload={"model": MODEL_KEY, "count": len(results)}))
            db.commit()
        except WorkCancelled:
            acknowledge_cancellation(db, UUID(run_id))
        except Exception:
            db.rollback()
            run = db.get(AgentRun, UUID(run_id))
            if run:
                run.status, run.completed_at = "FAILED", datetime.now(UTC)
                run.error = "Project skill matching failed; check Gemini, the local embedding model, and the skill index"
                db.commit()


@celery_app.task(name="careeros.analyze_project")
@workflow
def analyze_project_task(run_id: str) -> None:
    with SessionLocal() as db:
        run = db.get(AgentRun, UUID(run_id))
        if run is None or run.status != "PENDING":
            return
        try:
            checkpoint(db, run)
            if not _claim_run(db, run, "analyze_readme"):
                return
            emit("Step", "Workflow started", "Review the selected repository README.")
            repo = db.scalar(select(Repository).where(Repository.id == UUID(run.input["repository_id"]), Repository.user_id == run.user_id))
            if not repo or not repo.readme_text:
                raise ValueError("Repository README unavailable")
            run.started_at = datetime.now(UTC)
            run.current_node = "analyze_readme"
            suggestions = extract_project_suggestions(repo.readme_text)
            checkpoint(db, run, lock=True)
            run.status, run.current_node, run.completed_at = "COMPLETED", "complete", datetime.now(UTC)
            run.output = {"repository_id": str(repo.id), "readme_sha": repo.readme_sha, "model": get_settings().gemini_model, "review_required": True, "suggestions": suggestions.model_dump()["facts"]}
            db.add(AgentRunEvent(agent_run_id=run.id, sequence_number=1, event_type="project_suggestions", payload={"repository_id": str(repo.id), "count": len(suggestions.facts), "review_required": True, "model": get_settings().gemini_model}))
            db.commit()
        except WorkCancelled:
            acknowledge_cancellation(db, UUID(run_id))
        except Exception:
            db.rollback()
            run = db.get(AgentRun, UUID(run_id))
            if run:
                run.status, run.completed_at = "FAILED", datetime.now(UTC)
                run.error = "Project analysis failed; check README size and Gemini configuration"
                db.commit()


@celery_app.task(name="careeros.sync_gmail")
@workflow
def sync_gmail_task(run_id: str) -> None:
    from app.services.applications import record_email_stage
    from app.services.email_classifier import classify_email
    from app.integrations.gemini.email_event import extract_email_event
    with SessionLocal() as db:
        run = db.get(AgentRun, UUID(run_id))
        if run is None or run.status != "PENDING":
            return
        client = None
        attempted_history = None
        attempted_credential = None
        try:
            checkpoint(db, run)
            if not _claim_run(db, run, "gmail_history"):
                return
            emit("Step", "Workflow started", "Check the connected account for new recruiting messages.")
            account = db.scalar(select(EmailAccount).where(EmailAccount.user_id == run.user_id).with_for_update())
            if not account or not account.active:
                raise ValueError("Gmail is not connected")
            attempted_history = account.history_id
            attempted_credential = account.encrypted_refresh_token
            refresh = Fernet(get_settings().token_encryption_key.encode()).decrypt(account.encrypted_refresh_token.encode()).decode()
            client = GmailClient(refresh)
            run.started_at, run.current_node = datetime.now(UTC), "gmail_classification"
            emit("Tool", "Gmail history", "Read eligible incoming messages since the saved checkpoint.")
            messages, history_id, started_at, baseline_created = client.fetch_changes(account.history_id, account.monitoring_started_at, on_step=lambda: checkpoint(db, run))
            added = ignored = 0
            applications = None
            for message in messages:
                checkpoint(db, run)
                if db.scalar(select(EmailMessage.id).where(EmailMessage.email_account_id == account.id, EmailMessage.provider_message_id == message.message_id)):
                    continue
                emit("Tool", "Local email classifier", "Determine whether this message is recruitment-related.")
                result = classify_email(message.subject, message.body)
                if result.category != "JOB_RELATED" or not message.body:
                    emit("Decision", "Skip message", "Message did not pass the local classification and body checks.")
                    ignored += 1
                    continue
                data, analysis_status = None, "CONSENT_REQUIRED"
                if account.cloud_analysis_enabled:
                    if applications is None:
                        rows = db.execute(select(Application.id, Application.status, Job.company,
                            Job.title, Job.external_id, Job.location).join(Job, Job.id == Application.job_id)
                            .where(Application.user_id == run.user_id, Application.tracked).order_by(Application.id))
                        applications = [dict(row._mapping, id=str(row.id)) for row in rows]
                    checkpoint(db, run)
                    data = extract_email_event(message.subject, message.body, message.sender, applications, message.received_at)
                    emit("Decision", "Application matching", "Matched a tracked application." if data["application_id"] else "Filed the message as unmatched.")
                    analysis_status = "MATCHED" if data["application_id"] else "UNMATCHED"
                statement = insert(EmailMessage).values(email_account_id=account.id, provider_message_id=message.message_id,
                    provider_thread_id=message.thread_id, sender=message.sender, subject=message.subject,
                    received_at=message.received_at, classification="JOB_RELATED", classifier_label=result.label,
                    classifier_score=result.score, local_category=result.category, analysis_status=analysis_status,
                    extracted_data=data).on_conflict_do_nothing(index_elements=[EmailMessage.email_account_id, EmailMessage.provider_message_id]).returning(EmailMessage.id)
                message_id = db.execute(statement).scalar_one_or_none()
                if message_id is not None:
                    added += 1
                    if analysis_status == "MATCHED":
                        app = db.scalar(select(Application).where(Application.id == UUID(data["application_id"]),
                            Application.user_id == run.user_id, Application.tracked).with_for_update())
                        stored = db.get(EmailMessage, message_id)
                        if app:
                            db.add(EmailApplicationLink(email_message_id=message_id, application_id=app.id, confirmed_by_user=False))
                            record_email_stage(db, app, stored)
                        else:
                            stored.analysis_status = "UNMATCHED"
                            stored.extracted_data = {**data, "application_id": None}
            checkpoint(db, run, lock=True)
            account.history_id, account.monitoring_started_at, account.last_sync_at = history_id, started_at, datetime.now(UTC)
            run.status, run.current_node, run.completed_at = "COMPLETED", "complete", datetime.now(UTC)
            run.output = {"messages_added": added, "baseline_created": baseline_created, "messages_ignored": ignored}
            db.add(AgentRunEvent(agent_run_id=run.id, sequence_number=1, event_type="gmail_metadata_synced", payload=run.output))
            db.add(AuditEvent(user_id=run.user_id, agent_run_id=run.id, action="gmail.synced", resource_type="email_account", resource_id=str(account.id), details={"messages_added": added, "baseline_created": baseline_created}))
            db.commit()
        except WorkCancelled:
            acknowledge_cancellation(db, UUID(run_id))
        except HistoryExpired:
            db.rollback()
            run = db.get(AgentRun, UUID(run_id))
            account = db.scalar(select(EmailAccount).where(EmailAccount.user_id == run.user_id).with_for_update())
            if account and account.history_id == attempted_history and account.encrypted_refresh_token == attempted_credential:
                account.auto_sync = False
            run.status, run.completed_at = "FAILED", datetime.now(UTC)
            run.error = "Gmail history expired; start from now to resume. Messages in the gap will not be imported."
            db.commit()
        except InvalidCredential:
            db.rollback()
            run = db.get(AgentRun, UUID(run_id))
            account = db.scalar(select(EmailAccount).where(EmailAccount.user_id == run.user_id).with_for_update())
            if account and account.encrypted_refresh_token == attempted_credential:
                account.active, account.auto_sync = False, False
            run.status, run.completed_at = "FAILED", datetime.now(UTC)
            run.error = "Gmail authorization expired or was revoked; reconnect to continue"
            db.commit()
        except Exception:
            db.rollback()
            run = db.get(AgentRun, UUID(run_id))
            if run:
                run.status, run.completed_at = "FAILED", datetime.now(UTC)
                run.error = "Gmail sync failed; check connection, provider access, and sync limits"
                db.commit()
        finally:
            if client:
                client.close()


@celery_app.task(name="careeros.schedule_gmail")
def schedule_gmail() -> int:
    now = datetime.now(UTC)
    queued = []
    with SessionLocal() as db:
        accounts = db.scalars(select(EmailAccount).join(MonitoringControl, MonitoringControl.user_id == EmailAccount.user_id)
            .where(EmailAccount.active.is_(True), EmailAccount.auto_sync.is_(True), MonitoringControl.enabled.is_(True))
            .with_for_update(of=EmailAccount, skip_locked=True).limit(100)).all()
        for account in accounts:
            if account.last_scheduled_at and account.last_scheduled_at > now - timedelta(seconds=50):
                continue
            exists = db.scalar(select(AgentRun.id).where(AgentRun.user_id == account.user_id, AgentRun.workflow_type == "gmail_sync", AgentRun.status.in_(["PENDING", "RUNNING"])).limit(1))
            if exists:
                continue
            run = AgentRun(user_id=account.user_id, workflow_type="gmail_sync", status="PENDING", input={"trigger": "schedule"})
            db.add(run)
            db.flush()
            account.last_scheduled_at = now
            queued.append(str(run.id))
        db.commit()
    for run_id in queued:
        sync_gmail_task.delay(run_id)
    return len(queued)


@celery_app.task(name="careeros.schedule_sources")
def schedule_sources() -> int:
    now = datetime.now(UTC)
    queued = []
    with SessionLocal() as db:
        controls = db.scalars(select(MonitoringControl).where(MonitoringControl.enabled.is_(True))
            .with_for_update(skip_locked=True).limit(100)).all()
        for control in controls:
            for workflow, enabled, last, interval in (
                ("job_discovery", bool(control.job_boards), control.last_job_scheduled_at, timedelta(hours=1)),
                ("github_scan", control.github_daily and db.get(GitHubConnection, control.user_id) is not None, control.last_github_scheduled_at, timedelta(days=1)),
            ):
                if not enabled or (last and now - last < interval):
                    continue
                exists = db.scalar(select(AgentRun.id).where(AgentRun.user_id == control.user_id, AgentRun.workflow_type == workflow, AgentRun.status.in_(["PENDING", "RUNNING"])).limit(1))
                if exists:
                    continue
                run = AgentRun(user_id=control.user_id, workflow_type=workflow, status="PENDING", input={"board_tokens": control.job_boards, "trigger": "schedule"} if workflow == "job_discovery" else {"trigger": "schedule"})
                db.add(run)
                db.flush()
                if workflow == "job_discovery":
                    control.last_job_scheduled_at = now
                else:
                    control.last_github_scheduled_at = now
                queued.append((str(run.id), workflow))
        db.commit()
    for run_id, workflow in queued:
        (discover_jobs_task if workflow == "job_discovery" else scan_github_task).delay(run_id)
    return len(queued)


class PreparationInputError(ValueError):
    pass


@celery_app.task(name="careeros.prepare_opportunity")
@workflow
def prepare_opportunity(run_id: str) -> None:
    from sqlalchemy import text
    from app.resume.compiler import compile_source, CompilationError
    from app.integrations.gemini.resume_bullets import draft_bullets
    from app.integrations.career_sources import import_link
    from app.integrations.career_pages import GOOGLE

    with SessionLocal() as db:
        run = db.get(AgentRun, UUID(run_id))
        if not run or run.status != "PENDING":
            return
        # Hold a transaction-scoped lock through preparation. Progress commits on
        # a separate connection so polling sees each step and crash recovery can retry.
        if not db.scalar(text("select pg_try_advisory_xact_lock(:key)"), {"key": run.id.int % (2**63)}):
            return
        db.refresh(run)
        if run.status != "PENDING":
            return
        if not _claim_run(db, run, "Analyzing job description"):
            return

        def stage(name):
            checkpoint(db, run)
            emit("Step", "Workflow started", "Prepare the selected role and its tailored résumé.")
            with SessionLocal() as progress:
                state = progress.get(AgentRun, run.id)
                state.started_at = state.started_at or datetime.now(UTC)
                state.current_node = name
                progress.commit()

        try:
            job = db.get(Job, UUID(run.input["job_id"]))
            stage("Analyzing job description")
            description = job.description or job.title
            if job.source == "google" and job.application_url.startswith(GOOGLE):
                emit("Tool", "Google Careers", "Read the full posting before extracting requirements.")
                detail = import_link(job.application_url)
                description = detail.description or description
            source = description_text(description)
            digest = hashlib.sha256(source.encode()).hexdigest()
            extraction = db.scalar(select(JobExtraction).where(JobExtraction.user_id == run.user_id,
                JobExtraction.job_id == job.id, JobExtraction.source_hash == job.content_hash)
                .order_by(JobExtraction.created_at.desc()).limit(1)) if description == job.description else None
            if extraction:
                emit("Decision", "Reuse requirements", "An extraction already exists for this job content.")
                requirements = extraction.requirements["requirements"]
            else:
                requirements = extract_requirements(description).model_dump()["requirements"]
                db.add(JobExtraction(user_id=run.user_id, job_id=job.id, run_id=run.id,
                    source_hash=job.content_hash if description == job.description else digest,
                    model=get_settings().gemini_model, requirements={"requirements": requirements}))
            stage("Matching GitHub projects")
            if not db.scalar(select(Repository.id).where(Repository.user_id == run.user_id,
                    Repository.readme_text.is_not(None)).limit(1)) and db.get(GitHubConnection, run.user_id):
                with SessionLocal() as scans:
                    scan = AgentRun(user_id=run.user_id, workflow_type="github_scan", status="PENDING", input={})
                    scans.add(scan)
                    scans.commit()
                    scan_github_task.run(str(scan.id))
            ranked = rank_projects(db, run.user_id, job, source, embed_texts, lambda: checkpoint(db, run), SessionLocal, include_nearest=True)
            selected = ranked[:3]
            emit("Decision", "Project selection", f"Selected {len(selected)} projects ranked by skill coverage and proximity.")
            if not selected:
                raise PreparationInputError("Cannot prepare a résumé without indexed project evidence and job skills. Check the GitHub sync and job description, then retry.")
            stage("Writing tailored project bullets")
            selected = draft_bullets(job.title, source, selected)
            stage("Compiling tailored résumé")
            user = db.get(User, run.user_id)
            snapshot = profile_snapshot(db, user)
            tex = render_tailored(snapshot, selected)
            pdf = compile_source(tex)
            checkpoint(db, run, lock=True)
            db.refresh(user, with_for_update=True)
            version = (db.scalar(select(func.max(ResumeVersion.version)).where(
                ResumeVersion.user_id == user.id, ResumeVersion.job_id == job.id)) or 0) + 1
            resume = ResumeVersion(user_id=user.id, job_id=job.id, version=version, tex=tex, pdf=pdf,
                checksum=hashlib.sha256(pdf).hexdigest(), content={"projects": selected, "requirements": requirements})
            db.add(resume)
            db.flush()
            run.output = {"draft_format": DRAFT_FORMAT, "profile_hash": profile_hash(snapshot), "job_hash": job.content_hash,
                          "skill_matches": [{"title": p["title"], "required": [m["required"] for m in p["matched_skills"]],
                                            "total": p["total_job_skills"]} for p in selected], "resume_id": str(resume.id), "projects": [p["title"] for p in selected]}
            run.status, run.current_node, run.completed_at = "COMPLETED", "Ready", datetime.now(UTC)
            db.commit()
        except WorkCancelled:
            acknowledge_cancellation(db, UUID(run_id))
        except Exception as exc:
            db.rollback()
            run = db.get(AgentRun, UUID(run_id))
            run.error = str(exc) if isinstance(exc, (CompilationError, PreparationInputError)) else f"{run.current_node} failed. Try preparing this opportunity again."
            run.status, run.completed_at = "FAILED", datetime.now(UTC)
            db.commit()
