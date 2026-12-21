"""API v1 router aggregator."""

from fastapi import APIRouter

from app.api.v1 import auth, dashboard, elements_audit, exports, files_jobs, works_projects


api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(dashboard.router)
api_router.include_router(works_projects.router)
api_router.include_router(files_jobs.router)
api_router.include_router(elements_audit.router)
api_router.include_router(exports.router)
