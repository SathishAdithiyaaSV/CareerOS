from fastapi import FastAPI
from app.api.applications import router as applications_router

from app.api.calendar import router as calendar_router
from app.api.auth import router as auth_router
from app.api.health import router as health_router
from app.api.jobs import router as jobs_router
from app.api.profile import router as profile_router
from app.api.projects import router as projects_router
from app.api.runs import router as runs_router
from app.api.github_auth import router as github_auth_router
from app.api.gmail_auth import router as gmail_auth_router
from app.api.resumes import router as resumes_router
from app.api.monitoring import router as monitoring_router

app = FastAPI(title="CareerOS API", version="0.1.0")
app.include_router(calendar_router, prefix="/api/v1")
app.include_router(health_router, prefix="/api/v1")
app.include_router(auth_router, prefix="/api/v1")
app.include_router(profile_router, prefix="/api/v1")
app.include_router(jobs_router, prefix="/api/v1")
app.include_router(applications_router, prefix="/api/v1")
app.include_router(runs_router, prefix="/api/v1")
app.include_router(projects_router, prefix="/api/v1")
app.include_router(resumes_router, prefix="/api/v1")
app.include_router(github_auth_router)
app.include_router(gmail_auth_router)
app.include_router(monitoring_router, prefix="/api/v1")
