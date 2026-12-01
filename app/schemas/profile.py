from datetime import datetime
from enum import Enum
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ColumnType(str, Enum):
    NUMERIC = "numeric"
    CATEGORICAL = "categorical"
    DATETIME = "datetime"
    BOOLEAN = "boolean"


class NumericStats(BaseModel):
    count: int
    mean: float | None
    std: float | None
    min: float | None
    q1: float | None
    median: float | None
    q3: float | None
    max: float | None
    outlier_method: str = "iqr"
    iqr_lower_bound: float | None
    iqr_upper_bound: float | None
    outlier_count: int
    outlier_pct: float


class TopValue(BaseModel):
    value: str
    count: int


class CategoricalStats(BaseModel):
    top_values: list[TopValue]


class DatetimeStats(BaseModel):
    min: str | None
    max: str | None
    span_days: float | None


class BooleanStats(BaseModel):
    true_count: int
    false_count: int


class ColumnProfile(BaseModel):
    name: str
    position: int
    inferred_type: ColumnType
    pandas_dtype: str
    non_null_count: int
    missing_count: int
    missing_pct: float
    unique_count: int
    is_constant: bool
    numeric: NumericStats | None = None
    categorical: CategoricalStats | None = None
    datetime: DatetimeStats | None = None
    boolean: BooleanStats | None = None


class QualityBreakdown(BaseModel):
    completeness: float
    uniqueness: float
    outlier_free: float
    column_validity: float
    weights: dict[str, float]


class ProfileResult(BaseModel):
    """Output of the profiling service; persisted as a DatasetProfile row."""

    row_count: int
    column_count: int
    duplicate_row_count: int
    duplicate_row_pct: float
    missing_cell_count: int
    missing_cell_pct: float
    quality_score: float
    quality_breakdown: QualityBreakdown
    columns: list[ColumnProfile]


class DatasetProfileRead(ProfileResult):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    dataset_id: UUID
    created_at: datetime
    updated_at: datetime
