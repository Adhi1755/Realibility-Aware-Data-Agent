import os

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import text

from app.api.deps import DbSession, get_file_storage
from app.core.config import get_settings
from app.core.logging import get_logger
from app.schemas.common import HealthResponse, ReadinessResponse
from app.services.file_storage import FileStorage

router = APIRouter(tags=["health"])
logger = get_logger(__name__)


async def _db_up(session: DbSession) -> bool:
    try:
        await session.execute(text("SELECT 1"))
        return True
    except Exception:
        logger.exception("health_check_db_failed")
        return False


@router.get("/health", response_model=HealthResponse, summary="Health (database ping)")
async def health(session: DbSession, response: Response):
    up = await _db_up(session)
    if not up:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthResponse(
        status="ok" if up else "degraded", database="up" if up else "down", version=get_settings().app_version
    )


@router.get("/health/live", summary="Liveness probe (process is up)")
async def live():
    return {"status": "alive"}


@router.get("/health/ready", response_model=ReadinessResponse, summary="Readiness probe (can serve traffic)")
async def ready(session: DbSession, response: Response, storage: FileStorage = Depends(get_file_storage)):
    settings = get_settings()
    db = await _db_up(session)
    storage_ok = storage.upload_dir.is_dir() and os.access(storage.upload_dir, os.W_OK)
    checks = {"database": "up" if db else "down", "storage": "writable" if storage_ok else "unavailable"}
    ok = db and storage_ok
    if not ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(
        status="ready" if ok else "not_ready",
        checks=checks,
        llm_configured=settings.llm_configured,
        llm_provider=settings.llm_provider,
        llm_model=settings.planner_model,
        version=settings.app_version,
    )
