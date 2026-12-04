import uuid
from functools import lru_cache
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import NotFoundError, UnauthorizedError
from app.core.security import load_or_create_dev_secret
from app.db.session import get_db, get_sessionmaker
from app.models import Analysis, AnalysisRun, Dataset, QueryExecution, User
from app.services.auth_service import AuthService, LoginThrottle
from app.services.google_identity import GoogleVerifier, make_google_verifier
from app.services.analysis_planner import AnalysisPlanner
from app.services.analysis_service import AnalysisService
from app.services.audit_service import AuditService
from app.services.auditor import MethodologicalAuditor
from app.services.dataset_service import DatasetService
from app.services.dispatcher import InProcessDispatcher, RunDispatcher
from app.services.multiverse_runner import MultiverseRunner
from app.services.orchestrator import InProcessWorkflowDispatcher, WorkflowDispatcher, WorkflowOrchestrator
from app.services.provenance_service import ProvenanceService
from app.services.query_service import QueryService
from app.services.readiness_service import ReadinessService
from app.services.workflow_service import WorkflowService
from app.services.multiverse_service import MultiverseService
from app.services.reliability_service import ReliabilityService
from app.services.run_execution import SpecificationRunner
from app.services.file_storage import FileStorage
from app.services.gemini_llm import GeminiLLMClient
from app.services.llm import AnthropicLLMClient, LLMClient
from app.services.mock_llm import MockLLMClient

DbSession = Annotated[AsyncSession, Depends(get_db)]


def get_file_storage() -> FileStorage:
    settings = get_settings()
    return FileStorage(settings.upload_dir, settings.max_upload_size_bytes, settings.allowed_extensions)


@lru_cache
def _dev_auth_secret() -> str:
    return load_or_create_dev_secret(get_settings().upload_dir.parent / ".auth_secret")


def get_auth_secret() -> str:
    settings = get_settings()
    if settings.auth_secret_key and settings.auth_secret_key.get_secret_value():
        return settings.auth_secret_key.get_secret_value()
    if settings.app_env != "development":
        raise RuntimeError("AUTH_SECRET_KEY must be set when APP_ENV is not 'development'.")
    return _dev_auth_secret()


@lru_cache
def get_login_throttle() -> LoginThrottle:
    settings = get_settings()
    return LoginThrottle(settings.auth_login_max_attempts, settings.auth_login_window_seconds)


def get_google_verifier() -> GoogleVerifier:
    return make_google_verifier(get_settings().google_client_id)


def get_auth_service(
    session: DbSession,
    secret: Annotated[str, Depends(get_auth_secret)],
    throttle: Annotated[LoginThrottle, Depends(get_login_throttle)],
    google_verifier: Annotated[GoogleVerifier, Depends(get_google_verifier)],
) -> AuthService:
    return AuthService(session, secret, get_settings().auth_token_ttl_minutes * 60, throttle, google_verifier)


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]
_bearer = HTTPBearer(auto_error=False, description="Access token from POST /api/v1/auth/login")


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)], service: AuthServiceDep
) -> User:
    if credentials is None:
        raise UnauthorizedError("Sign in to use this endpoint.")
    return await service.user_from_token(credentials.credentials)


CurrentUser = Annotated[User, Depends(get_current_user)]

# Path parameter -> query for the owner of the dataset the resource belongs to.
_OWNER_QUERIES = {
    "dataset_id": lambda i: select(Dataset.owner_id).where(Dataset.id == i),
    "analysis_id": lambda i: select(Dataset.owner_id).join(Analysis, Analysis.dataset_id == Dataset.id).where(Analysis.id == i),
    "run_id": lambda i: select(Dataset.owner_id)
    .join(Analysis, Analysis.dataset_id == Dataset.id)
    .join(AnalysisRun, AnalysisRun.analysis_id == Analysis.id)
    .where(AnalysisRun.id == i),
    "execution_id": lambda i: select(Dataset.owner_id)
    .join(QueryExecution, QueryExecution.dataset_id == Dataset.id)
    .where(QueryExecution.id == i),
}


async def require_resource_access(request: Request, user: CurrentUser, session: DbSession) -> None:
    """Every data route requires a signed-in user, and any resource named in the path must belong to them.

    Someone else's resource answers 404 (same as a missing one) so ids cannot be probed.
    """
    for name, query in _OWNER_QUERIES.items():
        raw = request.path_params.get(name)
        if raw is None:
            continue
        try:
            resource_id = uuid.UUID(str(raw))
        except ValueError:
            continue  # the handler's own validation answers 422
        owners = (await session.execute(query(resource_id))).all()
        if owners and owners[0][0] != user.id:
            raise NotFoundError(f"{name.removesuffix('_id').capitalize()} {resource_id} not found.")


def get_dataset_service(
    session: DbSession, storage: Annotated[FileStorage, Depends(get_file_storage)], user: CurrentUser
) -> DatasetService:
    return DatasetService(session, storage, owner_id=user.id)


DatasetServiceDep = Annotated[DatasetService, Depends(get_dataset_service)]


def build_llm_client(model: str) -> LLMClient:
    """Create the configured provider's client (gemini | anthropic | mock)."""
    settings = get_settings()
    if settings.llm_provider == "mock":
        return MockLLMClient(settings.mock_llm_delay_seconds)
    if settings.llm_provider == "gemini":
        key = settings.gemini_api_key.get_secret_value() if settings.gemini_api_key else None
        return GeminiLLMClient(
            key or None,
            model,
            timeout=settings.llm_timeout_seconds,
            thinking_level=settings.gemini_thinking_level or None,
            requests_per_minute=settings.llm_requests_per_minute,
            max_retries=settings.llm_max_retries,
        )
    key = settings.anthropic_api_key.get_secret_value() if settings.anthropic_api_key else None
    return AnthropicLLMClient(key or None, model, max_tokens=settings.llm_max_tokens, timeout=settings.llm_timeout_seconds)


@lru_cache
def _anthropic_client() -> LLMClient:  # name kept: the planner client, whichever provider is configured
    return build_llm_client(get_settings().planner_model)


def get_llm_client() -> LLMClient:
    return _anthropic_client()


def get_analysis_service(
    session: DbSession,
    datasets: DatasetServiceDep,
    llm: Annotated[LLMClient, Depends(get_llm_client)],
) -> AnalysisService:
    planner = AnalysisPlanner(llm, max_attempts=get_settings().planner_max_attempts)
    return AnalysisService(session, datasets, planner)


AnalysisServiceDep = Annotated[AnalysisService, Depends(get_analysis_service)]


@lru_cache
def _default_dispatcher() -> InProcessDispatcher:
    settings = get_settings()
    spec_runner = SpecificationRunner(
        settings.multiverse_run_timeout_seconds, max_workers=settings.multiverse_max_concurrency
    )
    runner = MultiverseRunner(
        get_sessionmaker(),
        FileStorage(settings.upload_dir, settings.max_upload_size_bytes, settings.allowed_extensions),
        spec_runner,
        settings.multiverse_max_concurrency,
    )
    return InProcessDispatcher(runner)


def get_dispatcher() -> RunDispatcher:
    """Override this dependency to plug in a task-queue dispatcher."""
    return _default_dispatcher()


def get_multiverse_service(
    session: DbSession, dispatcher: Annotated[RunDispatcher, Depends(get_dispatcher)]
) -> MultiverseService:
    return MultiverseService(session, dispatcher, get_settings())


MultiverseServiceDep = Annotated[MultiverseService, Depends(get_multiverse_service)]


@lru_cache
def _auditor_client() -> LLMClient:
    settings = get_settings()
    if settings.auditor_model == settings.planner_model:
        return _anthropic_client()  # share one client (and one rate limiter) when the model is the same
    return build_llm_client(settings.auditor_model)


def get_auditor_llm_client() -> LLMClient:
    """Separate from the planner's client so the audit can use a different model."""
    return _auditor_client()


def get_audit_service(
    session: DbSession,
    storage: Annotated[FileStorage, Depends(get_file_storage)],
    llm: Annotated[LLMClient, Depends(get_auditor_llm_client)],
) -> AuditService:
    return AuditService(session, storage, MethodologicalAuditor(llm), get_settings())


def get_reliability_service(session: DbSession) -> ReliabilityService:
    return ReliabilityService(session, get_settings())


AuditServiceDep = Annotated[AuditService, Depends(get_audit_service)]
ReliabilityServiceDep = Annotated[ReliabilityService, Depends(get_reliability_service)]


@lru_cache
def _default_workflow_dispatcher() -> InProcessWorkflowDispatcher:
    settings = get_settings()
    orchestrator = WorkflowOrchestrator(
        get_sessionmaker(),
        FileStorage(settings.upload_dir, settings.max_upload_size_bytes, settings.allowed_extensions),
        _anthropic_client(),
        _auditor_client(),
        _default_dispatcher(),
        settings,
        poll_interval=settings.workflow_poll_interval_seconds,
    )
    return InProcessWorkflowDispatcher(orchestrator)


def get_workflow_dispatcher() -> WorkflowDispatcher:
    """Override this dependency to plug in a task-queue dispatcher."""
    return _default_workflow_dispatcher()


def get_workflow_service(
    session: DbSession,
    dispatcher: Annotated[WorkflowDispatcher, Depends(get_workflow_dispatcher)],
    multiverse: Annotated[MultiverseService, Depends(get_multiverse_service)],
) -> WorkflowService:
    return WorkflowService(session, dispatcher, multiverse, get_settings())


def get_provenance_service(session: DbSession, datasets: DatasetServiceDep) -> ProvenanceService:
    return ProvenanceService(session, datasets, get_settings())


WorkflowServiceDep = Annotated[WorkflowService, Depends(get_workflow_service)]
ProvenanceServiceDep = Annotated[ProvenanceService, Depends(get_provenance_service)]


def get_query_service(
    session: DbSession,
    datasets: DatasetServiceDep,
    storage: Annotated[FileStorage, Depends(get_file_storage)],
    llm: Annotated[LLMClient, Depends(get_llm_client)],
) -> QueryService:
    return QueryService(session, datasets, storage, llm, get_settings())


QueryServiceDep = Annotated[QueryService, Depends(get_query_service)]


def get_readiness_service(
    session: DbSession,
    datasets: DatasetServiceDep,
    storage: Annotated[FileStorage, Depends(get_file_storage)],
) -> ReadinessService:
    return ReadinessService(session, datasets, storage, get_settings())


ReadinessServiceDep = Annotated[ReadinessService, Depends(get_readiness_service)]
