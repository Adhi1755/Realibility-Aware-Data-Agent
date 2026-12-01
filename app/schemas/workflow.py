from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.audit import AuditRequest
from app.schemas.multiverse import AnalysisStatusRead, MultiverseConfig
from app.schemas.reliability import ReliabilityConfig


class WorkflowState(str, Enum):
    CREATED = "created"
    PLANNING = "planning"
    PRIMARY_ANALYSIS = "primary_analysis"
    GENERATING_SPECIFICATIONS = "generating_specifications"
    RUNNING_MULTIVERSE = "running_multiverse"
    AUDITING = "auditing"
    CALCULATING_RELIABILITY = "calculating_reliability"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


WORKFLOW_STEPS = (
    WorkflowState.PLANNING,
    WorkflowState.PRIMARY_ANALYSIS,
    WorkflowState.GENERATING_SPECIFICATIONS,
    WorkflowState.RUNNING_MULTIVERSE,
    WorkflowState.AUDITING,
    WorkflowState.CALCULATING_RELIABILITY,
)
TERMINAL_STATES = frozenset({WorkflowState.COMPLETED, WorkflowState.FAILED, WorkflowState.CANCELLED})


class StepStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    SKIPPED = "skipped"  # e.g. the plan already existed
    FAILED = "failed"
    CANCELLED = "cancelled"


class StepInfo(BaseModel):
    step: WorkflowState
    status: StepStatus
    progress: float = Field(ge=0, le=1)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    detail: str | None = None
    done: int | None = Field(default=None, description="Units finished so far (specifications run / audited).")
    total: int | None = Field(default=None, description="Total units in this step, when known.")


class RunWorkflowRequest(BaseModel):
    """Everything that configures a workflow run. All parts are optional; defaults give the standard 20-30 run flow."""

    model_config = ConfigDict(extra="forbid")

    multiverse: MultiverseConfig = Field(
        default_factory=MultiverseConfig,
        description="Allowed analytical variations. `wait` and `replace` are ignored here (the workflow always replaces).",
    )
    audit: AuditRequest = Field(default_factory=AuditRequest)
    reliability: ReliabilityConfig | None = Field(
        default=None, description="Score weights; defaults to the server configuration."
    )
    seed: int | None = Field(
        default=None, ge=0, le=2**32 - 1,
        description="Recorded for reproducibility. The current pipeline is fully deterministic; the seed is "
        "reserved for future stochastic methods.",
    )  # fmt: skip
    wait: bool = Field(default=False, description="Block until the workflow finishes (useful for scripts/tests).")


class RerunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reuse_plan: bool = Field(
        default=True,
        description="Reuse the stored analysis plan (fully reproducible). False asks the LLM planner again.",
    )
    wait: bool = False


class WorkflowStatusRead(AnalysisStatusRead):
    """`AnalysisStatusRead` (multiverse counts, run `progress`) plus the end-to-end workflow state."""

    job_id: UUID | None
    job_kind: str | None
    workflow_state: WorkflowState
    current_step: WorkflowState | None
    overall_progress: float = Field(ge=0, le=1, description="0-1 progress across the whole workflow.")
    steps: list[StepInfo]
    cancel_requested: bool
    error_code: str | None
    error_message: str | None
    started_at: datetime | None
    finished_at: datetime | None
    report_available: bool


class JobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    analysis_id: UUID
    kind: str
    parent_job_id: UUID | None
    state: WorkflowState
    steps: dict[str, Any]
    config: dict[str, Any]
    seed: int | None
    cancel_requested: bool
    error_code: str | None
    error_message: str | None
    reproducibility: dict[str, Any] | None
    comparison: dict[str, Any] | None
    request_id: str | None
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime
    updated_at: datetime


class JobList(BaseModel):
    items: list[JobRead]
    total: int
    limit: int
    offset: int


class AnalysisSummary(BaseModel):
    id: UUID
    dataset_id: UUID
    question: str
    status: str
    workflow_state: WorkflowState
    reliability_score: float | None
    reliability_level: str | None
    created_at: datetime


class AnalysisSummaryList(BaseModel):
    items: list[AnalysisSummary]
    total: int
    limit: int
    offset: int
