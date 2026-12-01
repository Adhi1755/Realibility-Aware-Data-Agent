"""Deterministic validation of an AnalysisPlan against the real dataset schema.

The plan comes from an LLM, so nothing in it is trusted: every column must exist and every
variable type must be compatible with the chosen statistical method.
"""

from collections.abc import Mapping

from app.core.exceptions import PlanValidationError
from app.schemas.analysis import (
    METHOD_ANALYSIS_TYPE,
    AnalysisPlan,
    AnalysisType,
    StatisticalMethod,
)
from app.schemas.profile import ColumnType

NUMERIC = ColumnType.NUMERIC
# Regression predictors of interest must be numeric or binary; covariates may also be categorical.
PREDICTOR_TYPES = {ColumnType.NUMERIC, ColumnType.BOOLEAN}
COVARIATE_TYPES = {ColumnType.NUMERIC, ColumnType.BOOLEAN, ColumnType.CATEGORICAL}


def _issue(field: str, code: str, message: str) -> dict[str, str]:
    return {"field": field, "code": code, "message": message}


def collect_plan_issues(plan: AnalysisPlan, column_types: Mapping[str, ColumnType]) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []

    # --- method / analysis type consistency
    if METHOD_ANALYSIS_TYPE[plan.method] != plan.analysis_type:
        issues.append(
            _issue(
                "method",
                "method_type_mismatch",
                f"Method '{plan.method.value}' is a {METHOD_ANALYSIS_TYPE[plan.method].value} method, "
                f"but analysis_type is '{plan.analysis_type.value}'.",
            )
        )

    # --- variable roles
    roles = (
        [("target_variable", plan.target_variable)]
        + [("predictor_variables", c) for c in plan.predictor_variables]
        + [("covariates", c) for c in plan.covariates]
    )
    seen: dict[str, str] = {}
    for field, name in roles:
        if name in seen:
            issues.append(
                _issue(field, "duplicate_variable", f"Column '{name}' is used more than once ({seen[name]} and {field}).")
            )
        seen.setdefault(name, field)

    # --- existence
    missing = {name for _, name in roles if name not in column_types}
    for field, name in roles:
        if name in missing:
            issues.append(_issue(field, "unknown_column", f"Column '{name}' does not exist in the dataset."))
    if missing:
        return issues  # type checks are meaningless for unknown columns

    # --- shape per method
    n_pred, n_cov = len(plan.predictor_variables), len(plan.covariates)
    if plan.method in (StatisticalMethod.PEARSON_CORRELATION, StatisticalMethod.SPEARMAN_CORRELATION):
        if n_pred != 1:
            issues.append(_issue("predictor_variables", "wrong_variable_count", "Correlation needs exactly one predictor."))
        if n_cov:
            issues.append(_issue("covariates", "covariates_not_supported", "Correlation does not support covariates."))
    elif plan.method is StatisticalMethod.SIMPLE_LINEAR_REGRESSION:
        if n_pred != 1:
            issues.append(_issue("predictor_variables", "wrong_variable_count", "Simple linear regression needs exactly one predictor."))
        if n_cov:
            issues.append(_issue("covariates", "covariates_not_supported", "Simple linear regression has no covariates; use multiple_linear_regression."))
    elif plan.method is StatisticalMethod.MULTIPLE_LINEAR_REGRESSION and n_pred + n_cov < 2:
        issues.append(
            _issue("predictor_variables", "wrong_variable_count", "Multiple linear regression needs at least two predictors/covariates in total.")
        )

    # --- type compatibility
    if column_types[plan.target_variable] is not NUMERIC:
        issues.append(
            _issue(
                "target_variable",
                "type_mismatch",
                f"Target '{plan.target_variable}' is {column_types[plan.target_variable].value}; "
                f"{plan.method.value} requires a numeric target.",
            )
        )
    if plan.analysis_type is AnalysisType.CORRELATION or plan.method in (
        StatisticalMethod.PEARSON_CORRELATION,
        StatisticalMethod.SPEARMAN_CORRELATION,
    ):
        allowed, label = {NUMERIC}, "numeric"
    else:
        allowed, label = PREDICTOR_TYPES, "numeric or boolean"
    for name in plan.predictor_variables:
        if column_types[name] not in allowed:
            issues.append(
                _issue(
                    "predictor_variables",
                    "type_mismatch",
                    f"Predictor '{name}' is {column_types[name].value}; {plan.method.value} requires {label} predictors.",
                )
            )
    for name in plan.covariates:
        if column_types[name] not in COVARIATE_TYPES:
            issues.append(
                _issue(
                    "covariates",
                    "type_mismatch",
                    f"Covariate '{name}' is {column_types[name].value}, which cannot be used in a regression.",
                )
            )
    return issues


def validate_plan(plan: AnalysisPlan, column_types: Mapping[str, ColumnType]) -> None:
    """Raise PlanValidationError listing every problem found."""
    issues = collect_plan_issues(plan, column_types)
    if issues:
        raise PlanValidationError("The analysis plan is not valid for this dataset.", details=issues)
