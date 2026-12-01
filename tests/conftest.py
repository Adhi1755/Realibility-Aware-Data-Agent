import io
from collections.abc import AsyncIterator

import httpx
import numpy as np
import pandas as pd
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.deps import (
    get_auditor_llm_client,
    get_auth_secret,
    get_current_user,
    get_dispatcher,
    get_file_storage,
    get_llm_client,
    get_login_throttle,
    get_workflow_dispatcher,
)
from app.db.base import Base
from app.db.session import get_db
from app.main import create_app
from app.models import User
from app.services.auth_service import LoginThrottle
from app.services.dispatcher import InProcessDispatcher
from app.services.file_storage import FileStorage
from app.core.config import get_settings
from app.services.multiverse_runner import MultiverseRunner
from app.services.orchestrator import InProcessWorkflowDispatcher, WorkflowOrchestrator
from app.services.run_execution import SpecificationRunner
from tests.fakes import FakeLLM, ReviewLLM, plan_dict


@pytest.fixture(autouse=True)
def hermetic_llm_settings(monkeypatch):
    """Tests must never depend on (or call out with) the developer's real API keys from .env."""
    settings = get_settings()
    monkeypatch.setattr(settings, "gemini_api_key", None)
    monkeypatch.setattr(settings, "anthropic_api_key", None)
    monkeypatch.setattr(settings, "llm_provider", "gemini")


@pytest_asyncio.fixture
async def session_factory(tmp_path) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'test.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest.fixture
def storage(tmp_path) -> FileStorage:
    return FileStorage(tmp_path / "uploads", max_size_bytes=1024 * 1024, allowed_extensions=(".csv", ".xlsx"))


@pytest.fixture
def llm() -> FakeLLM:
    return FakeLLM(plan_dict())


@pytest.fixture
def audit_llm() -> ReviewLLM:
    return ReviewLLM()


@pytest.fixture
def ads_csv() -> bytes:
    rng = np.random.default_rng(7)
    ad = rng.uniform(10, 100, 60).round(2)
    sales = (100 + 2.5 * ad + rng.normal(0, 15, 60)).round(2)
    df = pd.DataFrame({"advertising": ad, "sales": sales, "region": rng.choice(["n", "s"], 60)})
    return df.to_csv(index=False).encode()


@pytest.fixture
def spec_runner() -> SpecificationRunner:
    return SpecificationRunner(timeout_seconds=10, max_workers=4)


@pytest_asyncio.fixture
async def dispatcher(session_factory, storage, spec_runner) -> AsyncIterator[InProcessDispatcher]:
    d = InProcessDispatcher(MultiverseRunner(session_factory, storage, spec_runner, max_concurrency=4))
    yield d
    await d.shutdown()


@pytest_asyncio.fixture
async def workflow_dispatcher(session_factory, storage, llm, audit_llm, dispatcher) -> AsyncIterator[InProcessWorkflowDispatcher]:
    orchestrator = WorkflowOrchestrator(
        session_factory, storage, llm, audit_llm, dispatcher, get_settings(), poll_interval=0.02
    )
    d = InProcessWorkflowDispatcher(orchestrator)
    yield d
    await d.shutdown()


@pytest.fixture
def multi_csv() -> bytes:
    rng = np.random.default_rng(11)
    n = 120
    age = rng.integers(20, 65, n).astype(float)
    income = rng.normal(50, 12, n).round(2)
    ad = rng.uniform(10, 100, n).round(2)
    sales = (30 + 2.0 * ad + 0.3 * age + 0.2 * income + rng.normal(0, 12, n)).round(2)
    sales[0] = 900.0  # an outlier so that outlier strategies matter
    return pd.DataFrame({"advertising": ad, "sales": sales, "age": age, "income": income}).to_csv(index=False).encode()


@pytest.fixture
def app(session_factory, storage, llm, dispatcher, audit_llm, workflow_dispatcher):
    app = create_app()
    app.dependency_overrides[get_llm_client] = lambda: llm
    app.dependency_overrides[get_dispatcher] = lambda: dispatcher
    app.dependency_overrides[get_workflow_dispatcher] = lambda: workflow_dispatcher
    app.dependency_overrides[get_auditor_llm_client] = lambda: audit_llm

    async def override_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_file_storage] = lambda: storage
    app.dependency_overrides[get_auth_secret] = lambda: "test-signing-key-" + "x" * 32
    throttle = LoginThrottle(max_attempts=3, window_seconds=60)  # one instance per app, as in production
    app.dependency_overrides[get_login_throttle] = lambda: throttle
    return app


def _http(app) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test")


@pytest_asyncio.fixture
async def user(session_factory) -> User:
    """The account the default `client` is signed in as."""
    async with session_factory() as session:
        u = User(email="tester@example.com", name="Tester", password_hash="!")
        session.add(u)
        await session.commit()
        return u


@pytest_asyncio.fixture
async def client(app, user) -> AsyncIterator[httpx.AsyncClient]:
    """Signed in as `user` (authentication itself is exercised through `anon_client`)."""
    app.dependency_overrides[get_current_user] = lambda: user
    async with _http(app) as c:
        yield c


@pytest_asyncio.fixture
async def anon_client(app) -> AsyncIterator[httpx.AsyncClient]:
    """No credentials and the real authentication dependencies."""
    async with _http(app) as c:
        yield c


SAMPLE_CSV = (
    "id,age,city,active,signup\n"
    "1,25,Paris,true,2024-01-01\n"
    "2,31,London,false,2024-02-15\n"
    "3,29,Paris,true,2024-03-20\n"
    "4,,Berlin,true,2024-04-02\n"
    "5,400,London,false,2024-05-30\n"
    "2,31,London,false,2024-02-15\n"
).encode()


@pytest.fixture
def sample_csv() -> bytes:
    return SAMPLE_CSV


@pytest.fixture
def sample_xlsx() -> bytes:
    df = pd.DataFrame({"a": [1, 2, 3, 4], "b": ["x", "y", "x", None]})
    buf = io.BytesIO()
    df.to_excel(buf, index=False)
    return buf.getvalue()
