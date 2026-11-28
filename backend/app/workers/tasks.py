from uuid import UUID
from datetime import UTC, datetime, timedelta
import hashlib

from sqlalchemy import func, select

from app.db.models import AgentRun, AgentRunEvent, AuditEvent, Project, ProjectEvidence, ResumeVersion, User
from app.db.session import SessionLocal
from app.services.job_discovery import discover_greenhouse_boards
from app.workers.celery_app import celery_app
from app.resume.compiler import compile_resume
from app.resume.content import ResumeBullet, ResumeContent, ResumeProject


@celery_app.task(name="careeros.discover_jobs")
def discover_jobs_task(run_id: str) -> None:
    with SessionLocal() as db:
        run = db.scalar(select(AgentRun).where(AgentRun.id == UUID(run_id)).with_for_update())
        if run is None or run.status != "PENDING":
            return
        try:
            discover_greenhouse_boards(db, run, run.input["board_tokens"])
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
        except Exception as error:
            db.rollback()
            run = db.get(AgentRun, UUID(run_id))
            if run:
                run.status = "FAILED"
                run.completed_at = datetime.now(UTC)
                run.error = str(error) if isinstance(error, ValueError) else "Resume generation failed; check worker and compiler"
                db.commit()
            raise


@celery_app.task(name="careeros.recover_pending_discovery")
def recover_pending_discovery() -> int:
    """Republish older pending runs after a failed API-to-broker handoff.

    Duplicate delivery is safe: workers lock each run and check its status.
    """
    cutoff = datetime.now(UTC) - timedelta(minutes=2)
    with SessionLocal() as db:
        runs = list(db.execute(select(AgentRun.id, AgentRun.workflow_type).where(
            AgentRun.workflow_type.in_(["job_discovery", "resume_generation"]), AgentRun.status == "PENDING",
            AgentRun.created_at < cutoff,
        ).limit(100)))
    for run_id, workflow in runs:
        (discover_jobs_task if workflow == "job_discovery" else generate_resume_task).delay(str(run_id))
    return len(runs)
