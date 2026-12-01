from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.engine.plan import QueryPlan


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)


class DirectQueryRequest(BaseModel):
    """Run an explicit plan (no language model involved). Useful for scripts and for re-running edited plans."""

    plan: QueryPlan
    question: str = Field(default="(direct plan)", max_length=1000)


class QueryRerunRequest(BaseModel):
    against_dataset_id: UUID | None = Field(default=None, description="Rerun the stored plan against another dataset (e.g. a newer version).")


class ExecutionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    dataset_id: UUID
    dataset_fingerprint: str | None
    question: str
    status: str
    engine_version: str
    rerun_of_id: UUID | None
    reproduction: dict[str, Any] | None
    created_at: datetime
    record: dict[str, Any] = Field(description="The full execution record: plan, steps, accounting, method, result, validation, explanation.")


class ExecutionList(BaseModel):
    items: list[ExecutionRead]
    total: int
    limit: int
    offset: int


class AskRoute(str, Enum):
    QUERY = "query"  # answered by the verified query engine
    INFERENTIAL = "inferential"  # needs the full reliability pipeline (caller should start it)
    CLARIFY = "clarify"  # needs a more specific question; message says what is missing


class AskResponse(BaseModel):
    route: AskRoute
    message: str = ""
    interpreter: dict[str, Any] = Field(default_factory=dict)
    execution: ExecutionRead | None = None
    followups: list[ExecutionRead] = Field(default_factory=list, description="Derived analyses shown after `execution` (e.g. the “why” comparison).")


class ReproductionMode(str, Enum):
    REPRODUCTION = "reproduction"  # same dataset fingerprint: results should be identical
    RERUN_ON_DIFFERENT_DATA = "rerun_on_different_data"  # different fingerprint: a new result, not a reproduction
    NOT_REPRODUCIBLE = "not_reproducible"  # source data unavailable


class QueryRerunResponse(BaseModel):
    mode: ReproductionMode
    reproduced: bool | None = Field(description="True/False for a same-data reproduction; null when not comparable.")
    reason: str
    fingerprint_original: str | None
    fingerprint_current: str | None
    engine_version_original: str
    engine_version_current: str
    original_value: Any = None
    new_value: Any = None
    execution: ExecutionRead | None = None


class GraphNode(BaseModel):
    id: str
    type: str
    label: str
    detail: dict[str, Any]


class GraphEdge(BaseModel):
    source: str
    target: str


class ProvenanceGraph(BaseModel):
    execution_id: UUID
    nodes: list[GraphNode]
    edges: list[GraphEdge]
