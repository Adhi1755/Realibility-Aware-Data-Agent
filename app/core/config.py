from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore", env_ignore_empty=True)

    # Application
    app_name: str = "RADA"
    app_version: str = "0.1.0"
    app_env: str = "development"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"

    # Logging
    log_level: str = "INFO"
    log_json: bool = True

    # Database. DATABASE_URL wins if set; otherwise it is built from POSTGRES_*.
    database_url: str | None = None
    postgres_user: str = "rada"
    postgres_password: str = "rada"
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "rada"
    db_echo: bool = False
    db_pool_size: int = 5
    db_max_overflow: int = 10

    # Uploads
    upload_dir: Path = Path("storage/uploads")
    max_upload_size_mb: int = 50
    allowed_extensions: tuple[str, ...] = (".csv", ".xlsx")

    # LLM provider (planner + auditor). "gemini" (default), "anthropic", or "mock" (deterministic demo stand-in).
    llm_provider: str = "gemini"
    llm_model: str | None = None  # overrides the provider's default model for the planner
    auditor_llm_model: str | None = None  # overrides the model for the auditor (defaults to the planner's)
    llm_timeout_seconds: float = 60.0
    llm_requests_per_minute: int | None = None  # throttle (e.g. 10 for free-tier keys); None = unthrottled
    llm_max_retries: int = 6  # retries on 429 / 5xx / network errors (Gemini)
    planner_max_attempts: int = 2  # 1 initial try + repairs fed back with validation errors

    mock_llm_delay_seconds: float = 0.0  # LLM_PROVIDER=mock only: simulated latency per call

    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_thinking_level: str | None = "low"  # low = fast; unset to use the model default

    anthropic_api_key: SecretStr | None = None
    anthropic_model: str = "claude-sonnet-5-5"
    llm_max_tokens: int = 2048  # Anthropic only

    @property
    def planner_model(self) -> str:
        if self.llm_provider == "mock":
            return "mock-llm"
        return self.llm_model or (self.gemini_model if self.llm_provider == "gemini" else self.anthropic_model)

    @property
    def auditor_model(self) -> str:
        return "mock-llm" if self.llm_provider == "mock" else (self.auditor_llm_model or self.planner_model)

    @property
    def llm_configured(self) -> bool:
        if self.llm_provider == "mock":
            return True
        key = self.gemini_api_key if self.llm_provider == "gemini" else self.anthropic_api_key
        return key is not None and bool(key.get_secret_value())

    # Multiverse engine
    readiness_max_rows: int = 1_000_000  # interactive readiness refuses larger datasets with a clear error instead of truncating
    query_timeout_seconds: float = 30.0  # wall-clock limit for one structured query (a timed-out thread cannot be killed)
    multiverse_max_runs: int = 30
    multiverse_min_runs: int = 4
    multiverse_hard_max_runs: int = 200  # upper bound a request may ask for
    multiverse_max_concurrency: int = 4
    multiverse_run_timeout_seconds: float = 30.0

    # Auditor + reliability engine
    audit_llm_concurrency: int = 5
    audit_llm_max_reviews: int | None = None  # cap LLM reviews per audit (quota-limited keys); None = review every run
    reliability_weight_conclusion: float = 0.30
    reliability_weight_significance: float = 0.20
    reliability_weight_effect: float = 0.20
    reliability_weight_audit: float = 0.15
    reliability_weight_quality: float = 0.15
    reliability_effect_dispersion_cap: float = 2.0

    # Authentication (local accounts, bearer tokens)
    auth_secret_key: SecretStr | None = None  # signs access tokens; required outside development
    auth_token_ttl_minutes: int = 720
    auth_login_max_attempts: int = 8  # failed sign-ins per client + email ...
    auth_login_window_seconds: float = 300.0  # ... within this window, then 429

    # Sign in with Google (Google Identity Services). Create an OAuth 2.0 Web client at console.cloud.google.com; empty = disabled.
    google_client_id: str | None = None

    # Workflow / API layer
    workflow_default_seed: int = 42
    workflow_poll_interval_seconds: float = 0.25
    cors_origins: str = "http://localhost:3000"  # comma-separated; "*" allows any origin (no credentials)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @field_validator("database_url")
    @classmethod
    def _use_async_driver(cls, value: str | None) -> str | None:
        if value and value.startswith("postgresql://"):
            return value.replace("postgresql://", "postgresql+asyncpg://", 1)
        return value or None

    @property
    def sqlalchemy_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return URL.create(
            "postgresql+asyncpg",
            username=self.postgres_user,
            password=self.postgres_password,
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        ).render_as_string(hide_password=False)

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
