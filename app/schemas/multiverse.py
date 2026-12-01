from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.analysis import AnalysisResult, AnalysisStatus, MultiverseStatus, RunStatus
from app.schemas.specification import AnalysisSpecification, OutlierStrategy, StandardErrorType


class MultiverseConfig(BaseModel):
    """Allowed analytical variations. Unset limits fall back to server settings."""

    model_config = ConfigDict(extra="forbid")

    max_runs: int | None = Field(default=None, ge=1, description="Default 30.")
    min_runs: int | None = Field(default=None, ge=1)
    outlier_strategies: list[OutlierStrategy] = Field(
        default=[OutlierStrategy.NONE, OutlierStrategy.IQR_FILTER, OutlierStrategy.WINSORIZE], min_length=1
    )
    standard_errors: list[StandardErrorType] = Field(
        default=[StandardErrorType.CLASSICAL, StandardErrorType.HC3], min_length=1
    )
    candidate_covariates: list[str] = Field(
        default_factory=list,
        description="Extra covariates (beyond the plan's) that may be added or dropped. Validated against the dataset.",
    )
    max_covariate_set_size: int = Field(default=3, ge=0, le=8)
    wait: bool = Field(default=False, description="Block until every run has finished.")
    replace: bool = Field(default=False, description="Discard existing runs of this analysis first.")


class GenerationReport(BaseModel):
    candidates: int  # distinct valid specifications before applying max_runs
    selected: int
    truncated: bool
    max_runs: int
    min_runs: int
    covariate_pool: list[str]
    skipped_invalid: int
    notes: list[str] = Field(default_factory=list)


class MultiverseStarted(BaseModel):
    analysis_id: UUID
    multiverse_status: MultiverseStatus
    total_runs: int
    counts: dict[str, int]
    generation: GenerationReport


class AnalysisRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    analysis_id: UUID
    run_index: int
    is_baseline: bool
    spec_hash: str
    status: RunStatus
    specification: AnalysisSpecification
    result: AnalysisResult | None
    error_code: str | None
    error_message: str | None
    error_details: dict | list | None
    duration_ms: float | None
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AnalysisRunList(BaseModel):
    items: list[AnalysisRunRead]
    total: int
    limit: int
    offset: int


class AnalysisStatusRead(BaseModel):
    analysis_id: UUID
    analysis_status: AnalysisStatus
    multiverse_status: MultiverseStatus
    total_runs: int
    counts: dict[str, int]
    finished_runs: int
    progress: float
    multiverse_started_at: datetime | None
    multiverse_finished_at: datetime | None
