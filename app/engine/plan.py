"""Structured query plan: a closed, allowlisted description of an analytical operation."""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ENGINE_VERSION = "1.0.0"
MAX_LIMIT = 50


class Operation(str, Enum):
    DATASET_INFO = "dataset_info"
    AGGREGATE = "aggregate"
    GROUP_AGGREGATE = "group_aggregate"
    MISSING_VALUES = "missing_values"
    DUPLICATES = "duplicates"
    DISTRIBUTION = "distribution"
    TIME_AGGREGATE = "time_aggregate"
    CORRELATION = "correlation"
    COMPARE_GROUP = "compare_group"  # "why": how one group differs from all the others, with multiple-comparison correction


class Aggregation(str, Enum):
    SUM = "sum"
    MEAN = "mean"
    MEDIAN = "median"
    MIN = "min"
    MAX = "max"
    COUNT = "count"
    NUNIQUE = "nunique"


class FilterOp(str, Enum):
    EQ = "eq"
    NE = "ne"
    GT = "gt"
    GTE = "gte"
    LT = "lt"
    LTE = "lte"
    IN = "in"
    NOT_IN = "not_in"
    IS_NULL = "is_null"
    NOT_NULL = "not_null"
    CONTAINS = "contains"


class TimeGrain(str, Enum):
    DAY = "day"
    WEEK = "week"
    MONTH = "month"
    QUARTER = "quarter"
    YEAR = "year"


class CorrelationMethod(str, Enum):
    PEARSON = "pearson"
    SPEARMAN = "spearman"


Scalar = str | int | float | bool


class Filter(BaseModel):
    model_config = ConfigDict(extra="forbid")

    column: str = Field(min_length=1, max_length=200)
    op: FilterOp
    value: Scalar | list[Scalar] | None = None


class QueryPlan(BaseModel):
    """Every field is optional except `operation`; the validator decides which are required/allowed per operation."""

    model_config = ConfigDict(extra="forbid")

    operation: Operation
    metric: str | None = Field(default=None, max_length=200, description="Column being aggregated/summarised.")
    aggregation: Aggregation | None = None
    group_by: str | None = Field(default=None, max_length=200)
    date_column: str | None = Field(default=None, max_length=200)
    time_grain: TimeGrain | None = None
    columns: list[str] | None = Field(default=None, max_length=50, description="Columns for missing/duplicates/correlation.")
    correlation_method: CorrelationMethod | None = None
    filters: list[Filter] = Field(default_factory=list, max_length=10)
    sort: Literal["asc", "desc"] | None = None
    limit: int | None = Field(default=None, ge=1, le=MAX_LIMIT)
    include_share: bool = False
    group_value: str | None = Field(default=None, max_length=200, description="compare_group: the group to compare with all others.")
    min_group_size: int | None = Field(default=None, ge=1, le=1_000_000, description="group_aggregate: drop groups with fewer eligible rows (they rank unreliably).")


class InterpretationStatus(str, Enum):
    OK = "ok"
    INFERENTIAL = "inferential"  # needs the multiverse reliability pipeline, not a descriptive query
    NEEDS_CLARIFICATION = "needs_clarification"
    UNSUPPORTED = "unsupported"


class Interpretation(BaseModel):
    """What the interpreter (LLM or rules) understood. Only `ok` carries a plan, and it is still validated."""

    model_config = ConfigDict(extra="forbid")

    status: InterpretationStatus
    message: str = Field(default="", max_length=600)
    plan: QueryPlan | None = None
    explain: bool = Field(default=False, description="The user also asked WHY; compare the winning group with the others.")
