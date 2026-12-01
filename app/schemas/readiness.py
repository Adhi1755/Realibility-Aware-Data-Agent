"""API and domain schemas for the data-readiness pipeline."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class _Out(BaseModel):
    """Response models: fields with defaults are always present in the output, so clients get them as required."""

    model_config = ConfigDict(json_schema_serialization_defaults_required=True)


# ----------------------------------------------------------------------------- recommendations
class Confidence(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class RecKind(str, Enum):
    CONVERT_NUMERIC = "convert_numeric"
    CONVERT_DATETIME = "convert_datetime"
    CONVERT_BOOLEAN = "convert_boolean"
    CONVERT_TEXT = "convert_text"
    SET_MISSING_MARKERS = "set_missing_markers"
    NORMALIZE_CATEGORIES = "normalize_categories"


class ConversionStats(_Out):
    total_non_missing: int = 0
    convertible: int = 0
    failed: int = 0  # values that cannot be converted and are not missing markers
    marker_values: int = 0  # missing-marker strings ("NA", "unknown", ...) that would become missing
    new_missing_if_applied: int = 0
    failed_examples: list[str] = Field(default_factory=list)
    formats: dict[str, int] = Field(default_factory=dict)  # detected value formats / patterns and their counts


class Recommendation(_Out):
    kind: RecKind
    target_label: str  # friendly, e.g. "Number"
    confidence: Confidence
    reasons: list[str]
    warnings: list[str] = Field(default_factory=list)
    stats: ConversionStats = Field(default_factory=ConversionStats)
    params: dict[str, Any] = Field(default_factory=dict)  # detected format / mapping / markers
    requires_choice: bool = False  # e.g. ambiguous date formats: the user must pick one
    choices: list[str] = Field(default_factory=list)
    safe_to_bulk_apply: bool = False  # high confidence, lossless, no failed values
    spec: dict[str, Any] = Field(default_factory=dict)  # a ready-to-submit transformation spec (user may edit it)


class CellCounts(_Out):
    null: int = 0
    empty: int = 0
    whitespace: int = 0
    marker: int = 0
    value: int = 0


class Issue(_Out):
    code: str
    severity: Literal["error", "warning", "info"]
    certainty: Literal["confirmed", "possible"]
    message: str
    column: str | None = None
    action: str | None = None


class ColumnReadiness(_Out):
    name: str
    position: int
    storage_type: str  # technical pandas dtype
    current_label: str  # friendly
    inferred_type: str  # value-based: integer | decimal | boolean | datetime | text | empty
    semantic_type: str  # identifier | measurement | rating_or_ordinal | boolean | datetime | category | text | empty
    semantic_reasons: list[str] = Field(default_factory=list)
    counts: CellCounts
    non_null_count: int
    missing_count: int
    missing_pct: float
    distinct_count: int
    unique_pct: float
    samples: list[str] = Field(default_factory=list)
    invalid_count: int = 0
    stats: dict[str, Any] = Field(default_factory=dict)
    issues: list[Issue] = Field(default_factory=list)
    recommendation: Recommendation | None = None
    status: Literal["ok", "needs_action", "converted", "ignored", "kept_original"] = "ok"


class Overview(_Out):
    filename: str
    file_type: str
    file_size_bytes: int
    rows: int
    columns: int
    original_rows: int
    original_columns: int
    duplicate_rows: int
    missing_cells: int
    missing_pct: float
    marker_like_cells: int
    columns_with_type_mismatch: int
    issue_count: int
    quality_score: float | None
    transformations_applied: int


# ----------------------------------------------------------------------------- readiness
class ReadinessState(str, Enum):
    PASSED = "passed"
    NEEDS_REVIEW = "needs_review"
    BLOCKED = "blocked"


class ReadinessCheck(_Out):
    code: str
    level: Literal["blocking", "review", "info"]
    message: str
    column: str | None = None
    action: str | None = None


class TaskSpec(BaseModel):
    """The analysis the user intends to run; readiness is judged in that context."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["eda", "correlation", "regression", "classification", "time_series"]
    target: str | None = None
    predictors: list[str] = Field(default_factory=list, max_length=200)
    time_column: str | None = None


class ReadinessSummary(_Out):
    status: ReadinessState
    task: TaskSpec | None
    headline: str
    checks: list[ReadinessCheck]
    disclaimer: str = "Readiness is a rule-based assessment, not a guarantee that the data is correct."


# ----------------------------------------------------------------------------- transformation specs (closed allowlist)
class _Spec(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConvertNumeric(_Spec):
    kind: Literal["convert_numeric"] = "convert_numeric"
    column: str
    failed_policy: Literal["abort", "to_missing"] = "abort"
    approved_failed_as_missing: bool = False


class ConvertDatetime(_Spec):
    kind: Literal["convert_datetime"] = "convert_datetime"
    column: str
    format: str = Field(description="One of the supported strptime formats; ambiguous formats must be chosen explicitly.")
    failed_policy: Literal["abort", "to_missing"] = "abort"
    approved_failed_as_missing: bool = False


class ConvertBoolean(_Spec):
    kind: Literal["convert_boolean"] = "convert_boolean"
    column: str
    mapping: dict[str, bool] = Field(description="Lower-cased trimmed text -> true/false.", max_length=50)
    failed_policy: Literal["abort", "to_missing"] = "abort"
    approved_failed_as_missing: bool = False


class ConvertText(_Spec):
    kind: Literal["convert_text"] = "convert_text"
    column: str


class SetMissingMarkers(_Spec):
    kind: Literal["set_missing_markers"] = "set_missing_markers"
    column: str
    markers: list[str] = Field(min_length=1, max_length=30)


class NormalizeCategories(_Spec):
    kind: Literal["normalize_categories"] = "normalize_categories"
    column: str
    mapping: dict[str, str] = Field(min_length=1, max_length=500, description="Original label -> canonical label (exact match).")


class DropDuplicates(_Spec):
    kind: Literal["drop_duplicates"] = "drop_duplicates"
    subset: list[str] | None = None
    approved: bool = False


class DropRowsMissing(_Spec):
    kind: Literal["drop_rows_missing"] = "drop_rows_missing"
    columns: list[str] | None = None
    approved: bool = False


class DropColumns(_Spec):
    kind: Literal["drop_columns"] = "drop_columns"
    columns: list[str] = Field(min_length=1, max_length=200)
    approved: bool = False


class Impute(_Spec):
    kind: Literal["impute"] = "impute"
    column: str
    method: Literal["mean", "median", "mode", "constant"]
    value: str | float | None = None


class TreatOutliers(_Spec):
    kind: Literal["treat_outliers"] = "treat_outliers"
    column: str
    method: Literal["iqr", "zscore"] = "iqr"
    threshold: float | None = Field(default=None, gt=0, le=10)
    action: Literal["clip", "drop"]
    approved: bool = False


TransformSpec = Annotated[
    ConvertNumeric | ConvertDatetime | ConvertBoolean | ConvertText | SetMissingMarkers | NormalizeCategories
    | DropDuplicates | DropRowsMissing | DropColumns | Impute | TreatOutliers,
    Field(discriminator="kind"),
]


class PreviewRow(_Out):
    row: int  # 1-based position in the working dataset
    original: str | None
    proposed: str | None
    status: Literal["valid_conversion", "requires_handling", "becomes_missing", "unchanged", "changed", "removed"]


class TransformPreview(_Out):
    spec: dict[str, Any]
    summary: str
    rows_before: int
    rows_after: int
    affected_values: int
    converted: int
    failed: int
    new_missing: int
    previous_type: str | None
    new_type: str | None
    warnings: list[str]
    blocking: list[str] = Field(description="Reasons this spec cannot be applied as submitted (e.g. unresolved failures).")
    can_apply: bool
    needs_approval: bool
    sample: list[PreviewRow]


class TransformRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    spec: TransformSpec
    source: Literal["manual", "bulk_safe"] = "manual"


class TransformationRead(_Out):
    model_config = ConfigDict(from_attributes=True, json_schema_serialization_defaults_required=True)

    id: UUID
    dataset_id: UUID
    sequence: int
    kind: str
    columns: list[str]
    spec: dict[str, Any]
    report: dict[str, Any]
    status: str
    source: str
    created_at: datetime
    undone_at: datetime | None


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    column: str
    decision: Literal["ignore", "keep_original", "clear"]


class ReadinessReport(_Out):
    dataset_id: UUID
    working_fingerprint: str | None
    overview: Overview
    columns: list[ColumnReadiness]
    issues: list[Issue]
    readiness: ReadinessSummary
    history: list[TransformationRead]


class ApplyResult(_Out):
    transformation: TransformationRead
    report: ReadinessReport


class BulkApplyResult(_Out):
    applied: list[TransformationRead]
    skipped: list[dict[str, str]]
    report: ReadinessReport


class RowsPage(_Out):
    view: Literal["working", "original"]
    columns: list[str]
    rows: list[list[str | None]]
    flags: list[list[str]]  # per cell: "", "null", "empty", "whitespace", "marker"
    page: int
    page_size: int
    total_rows: int


class InspectRows(_Out):
    kind: Literal["duplicates", "outliers"]
    column: str | None
    method: str | None
    columns: list[str]
    rows: list[list[str | None]]
    row_numbers: list[int]
    total_flagged: int
    detail: str
