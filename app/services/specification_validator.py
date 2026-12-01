"""Validation of analysis specifications against the base plan and the real dataset schema.

Specifications are produced by the backend generator, but every one is validated anyway:
a specification may only vary the choices the multiverse is allowed to vary.
"""

from collections.abc import Collection, Mapping

from app.core.exceptions import PlanValidationError
from app.schemas.analysis import METHOD_ANALYSIS_TYPE, AnalysisPlan
from app.schemas.profile import ColumnType
from app.schemas.specification import AnalysisSpecification, StandardErrorType
from app.services.analysis_validator import collect_plan_issues


def _issue(field: str, code: str, message: str) -> dict[str, str]:
    return {"field": field, "code": code, "message": message}


def collect_specification_issues(
    spec: AnalysisSpecification,
    base_plan: AnalysisPlan,
    column_types: Mapping[str, ColumnType],
    allowed_covariates: Collection[str],
) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []

    # --- may only vary what the multiverse is allowed to vary
    if spec.target != base_plan.target_variable:
        issues.append(_issue("target", "target_changed", "The target variable is fixed by the plan."))
    if spec.predictor != base_plan.predictor_variables[0]:
        issues.append(_issue("predictor", "predictor_changed", "The primary predictor is fixed by the plan."))
    if spec.config.fixed_covariates != base_plan.predictor_variables[1:]:
        issues.append(_issue("config.fixed_covariates", "fixed_covariates_changed", "Must equal the plan's extra predictors."))
    if METHOD_ANALYSIS_TYPE[spec.model] != base_plan.analysis_type:
        issues.append(
            _issue("model", "model_family_changed", f"'{spec.model.value}' is not a {base_plan.analysis_type.value} method.")
        )
    allowed = set(allowed_covariates)
    for name in spec.covariates:
        if name not in allowed:
            issues.append(_issue("covariates", "covariate_not_allowed", f"'{name}' is not an allowed covariate."))

    # --- statistical validity (columns exist, types fit the method, variable counts)
    issues.extend(collect_plan_issues(spec.to_plan(base_plan), column_types))

    # --- method-specific options
    if base_plan.analysis_type.value == "correlation" and spec.standard_error is not StandardErrorType.CLASSICAL:
        issues.append(
            _issue("standard_error", "se_not_applicable", "Robust standard errors do not apply to correlation methods.")
        )
    return issues


def validate_specification(
    spec: AnalysisSpecification,
    base_plan: AnalysisPlan,
    column_types: Mapping[str, ColumnType],
    allowed_covariates: Collection[str],
) -> None:
    issues = collect_specification_issues(spec, base_plan, column_types, allowed_covariates)
    if issues:
        raise PlanValidationError("The analysis specification is not valid.", details=issues)
