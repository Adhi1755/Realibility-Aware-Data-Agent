import hashlib
import json
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.analysis import (
    METHOD_ANALYSIS_TYPE,
    AnalysisPlan,
    StatisticalMethod,
)


class OutlierStrategy(str, Enum):
    NONE = "none"
    IQR_FILTER = "iqr_filter"  # drop rows outside [Q1 - k*IQR, Q3 + k*IQR] on any numeric model column
    WINSORIZE = "winsorize"  # clip numeric model columns to [lower, upper] quantiles
    ZSCORE_FILTER = "zscore_filter"  # drop rows with |z| > threshold on any numeric model column


class StandardErrorType(str, Enum):
    CLASSICAL = "classical"
    HC0 = "HC0"
    HC1 = "HC1"
    HC2 = "HC2"
    HC3 = "HC3"


HC_COV_TYPE = {
    StandardErrorType.CLASSICAL: "nonrobust",
    StandardErrorType.HC0: "HC0",
    StandardErrorType.HC1: "HC1",
    StandardErrorType.HC2: "HC2",
    StandardErrorType.HC3: "HC3",
}


class ExecutionOptions(BaseModel):
    """The knobs the executor understands. Defaults reproduce the plain Phase 2 analysis."""

    model_config = ConfigDict(extra="forbid")

    outlier_strategy: OutlierStrategy = OutlierStrategy.NONE
    standard_error: StandardErrorType = StandardErrorType.CLASSICAL
    iqr_multiplier: float = Field(default=1.5, gt=0, le=10)
    winsor_lower: float = Field(default=0.05, ge=0, lt=0.5)
    winsor_upper: float = Field(default=0.95, gt=0.5, le=1)
    zscore_threshold: float = Field(default=3.0, gt=0, le=10)


class SpecificationConfig(BaseModel):
    """Additional configuration of a specification."""

    model_config = ConfigDict(extra="forbid")

    alpha: float = Field(default=0.05, gt=0, lt=0.5)
    # Extra predictors from the plan that stay in the model in every specification.
    fixed_covariates: list[str] = Field(default_factory=list)
    iqr_multiplier: float = Field(default=1.5, gt=0, le=10)
    winsor_lower: float = Field(default=0.05, ge=0, lt=0.5)
    winsor_upper: float = Field(default=0.95, gt=0.5, le=1)
    zscore_threshold: float = Field(default=3.0, gt=0, le=10)
    missing_data: Literal["listwise"] = "listwise"


class AnalysisSpecification(BaseModel):
    """One fully-specified, defensible analytical choice set. Always produced and validated by the
    backend; never trusted as-is from an LLM."""

    model_config = ConfigDict(extra="forbid")

    model: StatisticalMethod
    target: str
    predictor: str
    covariates: list[str] = Field(default_factory=list)
    outlier_strategy: OutlierStrategy = OutlierStrategy.NONE
    standard_error: StandardErrorType = StandardErrorType.CLASSICAL
    config: SpecificationConfig = Field(default_factory=SpecificationConfig)

    @model_validator(mode="after")
    def _winsor_order(self) -> "AnalysisSpecification":
        if self.config.winsor_lower >= self.config.winsor_upper:
            raise ValueError("winsor_lower must be smaller than winsor_upper")
        return self

    def canonical(self) -> dict:
        """Order-insensitive identity of the statistical choices (used for de-duplication)."""
        cfg = self.config
        key: dict = {
            "model": self.model.value,
            "target": self.target,
            "predictor": self.predictor,
            "covariates": sorted({*self.covariates, *cfg.fixed_covariates}),
            "outlier_strategy": self.outlier_strategy.value,
            "standard_error": self.standard_error.value,
            "alpha": cfg.alpha,
            "missing_data": cfg.missing_data,
        }
        if self.outlier_strategy is OutlierStrategy.IQR_FILTER:
            key["iqr_multiplier"] = cfg.iqr_multiplier
        elif self.outlier_strategy is OutlierStrategy.WINSORIZE:
            key["winsor"] = [cfg.winsor_lower, cfg.winsor_upper]
        elif self.outlier_strategy is OutlierStrategy.ZSCORE_FILTER:
            key["zscore_threshold"] = cfg.zscore_threshold
        return key

    @property
    def spec_hash(self) -> str:
        return hashlib.sha256(json.dumps(self.canonical(), sort_keys=True).encode()).hexdigest()

    def to_plan(self, base: AnalysisPlan) -> AnalysisPlan:
        """Express this specification as an AnalysisPlan the Phase 2 executor understands."""
        return base.model_copy(
            update={
                "target_variable": self.target,
                "predictor_variables": [self.predictor, *self.config.fixed_covariates],
                "covariates": list(self.covariates),
                "method": self.model,
                "analysis_type": METHOD_ANALYSIS_TYPE[self.model],
                "alpha": self.config.alpha,
            }
        )

    def to_options(self) -> ExecutionOptions:
        cfg = self.config
        return ExecutionOptions(
            outlier_strategy=self.outlier_strategy,
            standard_error=self.standard_error,
            iqr_multiplier=cfg.iqr_multiplier,
            winsor_lower=cfg.winsor_lower,
            winsor_upper=cfg.winsor_upper,
            zscore_threshold=cfg.zscore_threshold,
        )
