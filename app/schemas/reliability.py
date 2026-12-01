from enum import Enum
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


class Conclusion(str, Enum):
    POSITIVE = "positive"  # significant, positive effect
    NEGATIVE = "negative"  # significant, negative effect
    INSIGNIFICANT = "insignificant"


class ReliabilityClass(str, Enum):
    VERY_HIGH = "VERY_HIGH"
    HIGH = "HIGH"
    MODERATE = "MODERATE"
    LOW = "LOW"
    VERY_LOW = "VERY_LOW"


class ReliabilityConfig(BaseModel):
    """Weights of the RADA prototype reliability score. Must sum to 1."""

    conclusion_agreement: float = Field(default=0.30, ge=0)
    significance_stability: float = Field(default=0.20, ge=0)
    effect_stability: float = Field(default=0.20, ge=0)
    audit_pass_rate: float = Field(default=0.15, ge=0)
    data_quality: float = Field(default=0.15, ge=0)
    # Effect stability reaches 0 when estimates spread by this many standard errors.
    effect_dispersion_cap: float = Field(default=2.0, gt=0)

    @model_validator(mode="after")
    def _weights_sum_to_one(self) -> "ReliabilityConfig":
        total = (
            self.conclusion_agreement + self.significance_stability + self.effect_stability
            + self.audit_pass_rate + self.data_quality
        )  # fmt: skip
        if abs(total - 1.0) > 1e-6:
            raise ValueError(f"weights must sum to 1 (got {total:.6f})")
        return self


class ConclusionCounts(BaseModel):
    positive: int
    negative: int
    insignificant: int


class EffectSummary(BaseModel):
    effect_measure: str
    minimum: float
    maximum: float
    mean: float
    median: float
    std: float
    range: float
    coefficient_of_variation: float | None  # std / |mean|; None when the mean is ~0
    median_standard_error: float | None  # standard error implied by the confidence intervals
    dispersion_in_standard_errors: float | None  # std / median_standard_error
    effect_scale: float | None = None  # max(|median estimate|, median standard error): the yardstick for spread
    relative_dispersion: float | None = None  # std / effect_scale: what the effect-stability score is computed from


class AuditStats(BaseModel):
    passed: int
    passed_with_warning: int
    failed: int
    pass_rate: float  # (PASS + PASS_WITH_WARNING) / total runs x 100


class ScoreComponent(BaseModel):
    name: str
    value: float  # 0-100
    weight: float
    points: float  # value x weight
    explanation: str


class ReliabilityReport(BaseModel):
    analysis_id: UUID
    total_runs: int
    valid_runs: int
    invalid_runs: int
    failed_runs: int  # execution failed
    rejected_runs: int  # executed but audit verdict FAIL
    conclusions: ConclusionCounts
    dominant_conclusion: Conclusion | None
    dominant_conclusion_tie: bool
    conclusion_stability: float | None
    significance_stability: float | None
    effect: EffectSummary | None
    audit: AuditStats
    data_quality_score: float
    main_sensitivity_factor: str | None
    components: list[ScoreComponent]
    reliability_score: float
    classification: ReliabilityClass
    config: ReliabilityConfig
    formula: str
    warnings: list[str]
    disclaimer: str


# ---- sensitivity
class LevelStats(BaseModel):
    level: str
    runs: int
    mean_effect: float
    median_effect: float
    min_effect: float
    max_effect: float
    share_significant: float
    conclusions: ConclusionCounts


class DimensionSensitivity(BaseModel):
    dimension: str
    varied: bool
    levels: list[LevelStats]
    effect_impact: float  # share of effect-estimate variance explained by the dimension (eta^2), 0-1
    significance_impact: float  # impurity reduction of the significant/insignificant split, 0-1
    direction_impact: float  # impurity reduction of the effect sign, 0-1
    conclusion_impact: float  # impurity reduction of the dominant-conclusion label, 0-1
    overall_impact: float  # mean of the four impacts
    max_level_mean_difference: float  # largest gap between level mean effects (effect units)


class ConclusionFlip(BaseModel):
    run_id: UUID
    run_index: int
    conclusion: Conclusion
    differs_from_baseline_in: list[str]


class SensitivityReport(BaseModel):
    analysis_id: UUID
    valid_runs: int
    baseline_conclusion: Conclusion | None
    dimensions: list[DimensionSensitivity]  # ranked by overall_impact, descending
    main_sensitivity_factor: str | None
    main_factor_by: dict[str, str | None]  # per metric: effect / significance / direction / conclusion
    conclusion_flips: list[ConclusionFlip]
    notes: list[str]


# ---- specification curve
class CurveChoices(BaseModel):
    model: str
    covariates: list[str]
    outlier_strategy: str
    standard_error: str


class CurvePoint(BaseModel):
    rank: int
    run_id: UUID
    run_index: int
    is_baseline: bool
    effect: float
    ci_lower: float
    ci_upper: float
    p_value: float
    significant: bool
    direction: str
    conclusion: Conclusion
    sample_size: int
    audit_verdict: str
    choices: CurveChoices


class ExcludedRun(BaseModel):
    run_id: UUID
    run_index: int
    run_status: str
    audit_verdict: str | None
    reasons: list[str]
    choices: CurveChoices


class CurveDimension(BaseModel):
    dimension: str
    levels: list[str]


class CurveSummary(BaseModel):
    valid_runs: int
    excluded_runs: int
    effect_min: float | None
    effect_max: float | None
    effect_median: float | None
    share_significant: float | None


class SpecificationCurve(BaseModel):
    analysis_id: UUID
    effect_measure: str | None
    alpha: float | None
    points: list[CurvePoint]  # valid runs, sorted by effect ascending (the curve)
    excluded: list[ExcludedRun]
    dimensions: list[CurveDimension]  # rows of the choice-indicator panel
    summary: CurveSummary
