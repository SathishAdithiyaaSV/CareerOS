from uuid import UUID
from datetime import UTC, datetime, timedelta
import hashlib

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from cryptography.fernet import Fernet

from app.core.config import get_settings
from app.db.models import AgentRun, AgentRunEvent, AuditEvent, GitHubConnection, Job, JobExtraction, Project, ProjectEvidence, Repository, ResumeVersion, User
from app.db.session import SessionLocal
from app.services.job_discovery import discover_greenhouse_boards
from app.workers.celery_app import celery_app
from app.resume.compiler import compile_resume
from app.resume.content import ResumeBullet, ResumeContent, ResumeProject
from app.integrations.github.client import GitHubClient
from app.services.monitoring import WorkCancelled, acknowledge_cancellation, checkpoint
from app.integrations.gemini.job_requirements import extract_requirements


@celery_app.task(name="careeros.discover_jobs")
def discover_jobs_task(run_id: str) -> None:
    with SessionLocal() as db:
        run = db.scalar(select(AgentRun).where(AgentRun.id == UUID(run_id)).with_for_update())
        if run is None or run.status != "PENDING":
            return
        try:
            checkpoint(db, run)
            discover_greenhouse_boards(db, run, run.input["board_tokens"])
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
def generate_resume_task(run_id: str) -> None:
    with SessionLocal() as db:
        run = db.scalar(select(AgentRun).where(AgentRun.id == UUID(run_id)).with_for_update())
        if run is None or run.status != "PENDING":
            return
        try:
            checkpoint(db, run)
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
            tex, pdf = compile_resume(content, approved)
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
def scan_github_task(run_id: str) -> None:
    with SessionLocal() as db:
        run = db.scalar(select(AgentRun).where(AgentRun.id == UUID(run_id)).with_for_update())
        if run is None or run.status != "PENDING":
            return
        client = None
        try:
            checkpoint(db, run)
            connection = db.scalar(select(GitHubConnection).where(GitHubConnection.user_id == run.user_id).with_for_update())
            if not connection:
                raise ValueError("GitHub is not connected")
            token = Fernet(get_settings().token_encryption_key.encode()).decrypt(connection.encrypted_token.encode()).decode()
            client = GitHubClient(token=token)
            repositories, truncated = client.list_owned_public_repositories(connection.github_user_id)
            run.started_at = datetime.now(UTC)
            run.current_node = "scan_repositories"
            succeeded = failed = 0
            for sequence, repository in enumerate(repositories, start=1):
                checkpoint(db, run)
                try:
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
                        db.execute(statement.on_conflict_do_update(index_elements=[Repository.user_id, Repository.github_repo_id], set_={key: getattr(statement.excluded, key) for key in values if key not in {"user_id", "github_repo_id"}}))
                    succeeded += 1
                    event_type = "repository_scanned"
                except Exception:
                    failed += 1
                    event_type = "repository_failed"
                db.add(AgentRunEvent(agent_run_id=run.id, sequence_number=sequence, event_type=event_type,
                                     payload={"github_repo_id": repository.github_id}))
            run.status = "COMPLETED_WITH_ERRORS" if failed else "COMPLETED"
            run.completed_at = datetime.now(UTC)
            run.current_node = "complete"
            run.output = {"scanned": succeeded, "failed": failed, "truncated": truncated}
            checkpoint(db, run, lock=True)
            db.add(AuditEvent(user_id=run.user_id, agent_run_id=run.id, action="github.scan_completed", resource_type="github_connection", resource_id=None, details=run.output))
            db.commit()
        except WorkCancelled:
            acknowledge_cancellation(db, UUID(run_id))
        except Exception:
            db.rollback()
            run = db.get(AgentRun, UUID(run_id))
            if run:
                run.status = "FAILED"
                run.completed_at = datetime.now(UTC)
                run.error = "GitHub scan failed; check connection and provider access"
                db.commit()
            raise
        finally:
            if client:
                client.close()


@celery_app.task(name="careeros.extract_job_requirements")
def extract_job_requirements_task(run_id: str) -> None:
    with SessionLocal() as db:
        run = db.scalar(select(AgentRun).where(AgentRun.id == UUID(run_id)).with_for_update())
        if run is None or run.status != "PENDING":
            return
        try:
            checkpoint(db, run)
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
            AgentRun.workflow_type.in_(["job_discovery", "resume_generation", "github_scan", "job_requirements"]), AgentRun.status == "PENDING",
            AgentRun.created_at < cutoff,
        ).limit(100)))
    for run_id, workflow in runs:
        {"job_discovery": discover_jobs_task, "resume_generation": generate_resume_task, "github_scan": scan_github_task, "job_requirements": extract_job_requirements_task}[workflow].delay(str(run_id))
    return len(runs)
