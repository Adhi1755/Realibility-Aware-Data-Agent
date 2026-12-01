from datetime import datetime
from enum import Enum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AnalysisStatus(str, Enum):
    PENDING = "pending"
    PLANNING = "planning"
    EXECUTING = "executing"
    COMPLETED = "completed"
    FAILED = "failed"


class RunStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    AUDITED = "audited"  # set by the future Auditor
    REJECTED = "rejected"  # set by the future Auditor


class MultiverseStatus(str, Enum):
    NOT_STARTED = "not_started"
    RUNNING = "running"
    COMPLETED = "completed"  # finished with at least one successful run
    FAILED = "failed"  # finished, no run succeeded
    CANCELLED = "cancelled"


class AnalysisType(str, Enum):
    CORRELATION = "correlation"
    REGRESSION = "regression"


class StatisticalMethod(str, Enum):
    PEARSON_CORRELATION = "pearson_correlation"
    SPEARMAN_CORRELATION = "spearman_correlation"
    SIMPLE_LINEAR_REGRESSION = "simple_linear_regression"
    MULTIPLE_LINEAR_REGRESSION = "multiple_linear_regression"


METHOD_ANALYSIS_TYPE = {
    StatisticalMethod.PEARSON_CORRELATION: AnalysisType.CORRELATION,
    StatisticalMethod.SPEARMAN_CORRELATION: AnalysisType.CORRELATION,
    StatisticalMethod.SIMPLE_LINEAR_REGRESSION: AnalysisType.REGRESSION,
    StatisticalMethod.MULTIPLE_LINEAR_REGRESSION: AnalysisType.REGRESSION,
}


class Hypothesis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    null: str = Field(description="The null hypothesis, in plain words.")
    alternative: str = Field(description="The alternative hypothesis, in plain words.")


class AnalysisPlan(BaseModel):
    """Structured plan produced by the LLM planner. It is data only; the executor decides what runs."""

    model_config = ConfigDict(extra="forbid")

    target_variable: str = Field(description="Exact column name of the outcome/dependent variable.")
    predictor_variables: list[str] = Field(
        min_length=1,
        description="Exact column names of the explanatory variable(s) of interest. "
        "The first one is the primary predictor whose effect is reported.",
    )
    covariates: list[str] = Field(
        default_factory=list,
        description="Exact column names of control variables (regression only).",
    )
    analysis_type: AnalysisType
    method: StatisticalMethod
    hypothesis: Hypothesis
    assumptions: list[str] = Field(description="Statistical assumptions the method relies on.")
    rationale: str = Field(description="Short justification for the chosen variables and method.")
    alpha: float = Field(default=0.05, gt=0, lt=0.5, description="Significance level; use 0.05.")


class ConfidenceInterval(BaseModel):
    lower: float
    upper: float
    level: float


class Direction(str, Enum):
    POSITIVE = "positive"
    NEGATIVE = "negative"
    NONE = "none"


class CoefficientRow(BaseModel):
    term: str
    estimate: float
    std_error: float
    statistic: float | None
    p_value: float
    ci_lower: float
    ci_upper: float


class ModelFit(BaseModel):
    r_squared: float
    adj_r_squared: float
    f_statistic: float | None
    f_p_value: float | None


class AnalysisResult(BaseModel):
    """The single result format every method is normalised into."""

    method: StatisticalMethod
    analysis_type: AnalysisType
    target_variable: str
    predictor_variables: list[str]
    covariates: list[str]
    primary_predictor: str
    effect_measure: str  # "pearson_r" | "spearman_rho" | "regression_coefficient"
    effect_estimate: float
    standard_error: float | None
    test_statistic: float | None
    p_value: float
    confidence_interval: ConfidenceInterval
    alpha: float
    significant: bool
    direction: Direction
    sample_size: int
    rows_dropped_missing: int
    rows_dropped_outliers: int = 0
    values_modified_outliers: int = 0
    outlier_strategy: str = "none"
    standard_error_type: str = "classical"
    model_fit: ModelFit | None = None
    coefficients: list[CoefficientRow] | None = None
    warnings: list[str] = Field(default_factory=list)


class AnalysisCreate(BaseModel):
    dataset_id: UUID
    question: str = Field(min_length=5, max_length=2000)
    plan_now: bool = Field(
        default=True,
        description="False creates the analysis without calling the LLM; start the whole workflow with POST /analyses/{id}/run.",
    )


class AnalysisRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    dataset_id: UUID
    question: str
    status: AnalysisStatus
    plan: AnalysisPlan | None
    result: AnalysisResult | None
    error_code: str | None
    error_message: str | None
    llm_model: str | None
    multiverse_status: MultiverseStatus
    created_at: datetime
    updated_at: datetime


class AnalysisList(BaseModel):
    items: list[AnalysisRead]
    total: int
    limit: int
    offset: int
