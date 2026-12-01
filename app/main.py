import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.routing import APIRoute

from app.api import deps
from app.api.health import router as health_router
from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging, get_logger, request_id_ctx
from app.db.session import dispose_engine

logger = get_logger("app.request")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    deps.get_auth_secret()  # fail fast: outside development a missing AUTH_SECRET_KEY must not surface on the first request
    logger.info("startup", extra={"env": settings.app_env, "version": settings.app_version})
    try:
        recovered = await deps._default_dispatcher().runner.recover_interrupted()
        jobs = await deps._default_workflow_dispatcher().recover_interrupted()
        if recovered or jobs:
            logger.warning("recovered_interrupted_work", extra={"multiverses": recovered, "workflow_jobs": jobs})
    except Exception:
        logger.exception("recovery_failed")
    yield
    await deps._default_workflow_dispatcher().shutdown()
    await deps._default_dispatcher().shutdown()
    await dispose_engine()
    logger.info("shutdown")


OPENAPI_TAGS = [
    {"name": "auth", "description": "Local accounts: register, sign in, current user."},
    {"name": "workflow", "description": "Run, rerun, cancel and monitor the end-to-end RADA workflow."},
    {"name": "reports", "description": "The unified reliability report and the analytical provenance."},
    {"name": "datasets", "description": "Upload and profile datasets."},
    {"name": "analyses", "description": "Individual pipeline stages: plan, multiverse, audit, reliability, sensitivity."},
    {"name": "runs", "description": "Single multiverse runs and their audits."},
    {"name": "health", "description": "Liveness, readiness and health probes."},
]

DESCRIPTION = """
**RADA - Reliability-Aware Data Agent.** Ask a question about a dataset; RADA plans the analysis (LLM),
runs it deterministically, repeats it across 20-30 defensible specifications, audits every run
independently and reports how reliable the conclusion is.

Typical flow: `POST /datasets/upload` -> `POST /analyses {plan_now:false}` -> `POST /analyses/{id}/run`
-> poll `GET /analyses/{id}/status` -> `GET /analyses/{id}/report`.

All data endpoints need `Authorization: Bearer <token>` from `POST /auth/register` or `POST /auth/login`,
and only ever return the signed-in account's own datasets and analyses.

Every response carries `X-Request-ID` (send your own, or `X-Correlation-ID`, to correlate logs). Errors share
one shape: `{"error": {"code", "message", "details?"}, "request_id"}`. The reliability score is a prototype
metric and is not scientifically validated.
"""


def _operation_id(route: APIRoute) -> str:
    return f"{route.tags[0]}_{route.name}" if route.tags else route.name


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=f"{settings.app_name} API",
        description=DESCRIPTION,
        version=settings.app_version,
        debug=settings.debug,
        lifespan=lifespan,
        openapi_tags=OPENAPI_TAGS,
        generate_unique_id_function=_operation_id,
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or request.headers.get("X-Correlation-ID") or uuid.uuid4().hex
        token = request_id_ctx.set(request_id)
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("request_failed", extra={"method": request.method, "path": request.url.path})
            raise
        else:
            response.headers["X-Request-ID"] = request_id
            response.headers["X-Correlation-ID"] = request_id
            logger.info(
                "request",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "duration_ms": round((time.perf_counter() - start) * 1000, 2),
                },
            )
            return response
        finally:
            request_id_ctx.reset(token)

    origins = settings.cors_origin_list
    app.add_middleware(  # added last = outermost, so CORS headers are present on every response
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID", "X-Correlation-ID"],
    )
    register_exception_handlers(app)
    app.include_router(health_router)
    app.include_router(api_router, prefix=settings.api_v1_prefix)
    return app


app = create_app()
