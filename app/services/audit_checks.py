"""Deterministic audit checks. Pure functions: no DB, no LLM.

These decide hard failures. The LLM review (services/auditor.py) can only make a verdict stricter,
never rescue a run that fails here.
"""

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass

import pandas as pd

from app.schemas.analysis import METHOD_ANALYSIS_TYPE, AnalysisPlan, AnalysisResult, RunStatus
from app.schemas.audit import (
    AuditCheck,
    AuditVerdict,
    CheckStatus,
    ReproducibilityCheck,
    ReproducibilityStatus,
)
from app.schemas.profile import ColumnType
from app.schemas.specification import AnalysisSpecification, ExecutionOptions, StandardErrorType
from app.services.analysis_executor import MIN_OBSERVATIONS, SMALL_SAMPLE
from app.services.analysis_validator import collect_plan_issues

HEAVY_OUTLIER_REMOVAL = 0.10  # warn when > 10% of rows were removed as outliers
HEAVY_MISSING_DROP = 0.20  # warn when > 20% of rows were dropped for missing values
REL_TOL, ABS_TOL = 1e-9, 1e-12


@dataclass(frozen=True)
class DatasetContext:
    dataset_exists: bool
    file_exists: bool
    row_count: int
    column_types: Mapping[str, ColumnType]


def _check(name: str, ok: bool, ok_msg: str, fail_msg: str) -> AuditCheck:
    return AuditCheck(name=name, status=CheckStatus.PASSED if ok else CheckStatus.FAILED, message=ok_msg if ok else fail_msg)


def _finite(x: object) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _skipped(name: str, why: str) -> AuditCheck:
    return AuditCheck(name=name, status=CheckStatus.SKIPPED, message=why)


def _result_checks(result: AnalysisResult, ctx: DatasetContext) -> list[AuditCheck]:
    checks = [
        _check(
            "p_value_valid",
            _finite(result.p_value) and 0.0 <= result.p_value <= 1.0,
            f"p-value {result.p_value:.3g} is within [0, 1].",
            f"p-value {result.p_value!r} is not a finite number in [0, 1].",
        ),
        _check(
            "effect_finite",
            _finite(result.effect_estimate)
            and (result.standard_error is None or (_finite(result.standard_error) and result.standard_error >= 0)),
            "Effect estimate (and standard error) are finite.",
            "Effect estimate or standard error is not finite (or the standard error is negative).",
        ),
        _check(
            "sample_size_valid",
            isinstance(result.sample_size, int)
            and MIN_OBSERVATIONS <= result.sample_size <= max(ctx.row_count, MIN_OBSERVATIONS),
            f"Sample size {result.sample_size} is plausible (dataset has {ctx.row_count} rows).",
            f"Sample size {result.sample_size} is outside [{MIN_OBSERVATIONS}, {ctx.row_count}].",
        ),
    ]

    ci = result.confidence_interval
    tol = 1e-9 * max(1.0, abs(result.effect_estimate) if _finite(result.effect_estimate) else 1.0)
    ci_ok = (
        _finite(ci.lower)
        and _finite(ci.upper)
        and ci.lower <= ci.upper
        and _finite(result.effect_estimate)
        and ci.lower - tol <= result.effect_estimate <= ci.upper + tol
        and 0 < ci.level < 1
        and math.isclose(ci.level, 1 - result.alpha, rel_tol=1e-9, abs_tol=1e-9)
    )
    checks.append(
        _check(
            "confidence_interval_valid",
            ci_ok,
            "Confidence interval is finite, ordered, contains the estimate and matches alpha.",
            f"Confidence interval [{ci.lower!r}, {ci.upper!r}] (level {ci.level!r}) is invalid for estimate "
            f"{result.effect_estimate!r}.",
        )
    )

    consistent = True
    if _finite(result.p_value) and _finite(result.effect_estimate):
        expected_dir = "positive" if result.effect_estimate > 0 else "negative" if result.effect_estimate < 0 else "none"
        consistent = (result.significant == (result.p_value < result.alpha)) and result.direction.value == expected_dir
    checks.append(
        _check(
            "result_consistent",
            consistent,
            "Significance flag and direction agree with p-value, alpha and the estimate.",
            "Significance flag or direction contradicts the p-value / estimate.",
        )
    )

    # ---- soft warnings
    n = result.sample_size if isinstance(result.sample_size, int) else 0
    if 0 < n < SMALL_SAMPLE:
        checks.append(AuditCheck(name="small_sample", status=CheckStatus.WARNING, message=f"Small sample (n={n})."))
    removed = result.rows_dropped_outliers
    if n + removed > 0 and removed / (n + removed) > HEAVY_OUTLIER_REMOVAL:
        checks.append(
            AuditCheck(
                name="heavy_outlier_removal",
                status=CheckStatus.WARNING,
                message=f"{removed} rows ({removed / (n + removed):.0%}) were removed as outliers.",
            )
        )
    missing = result.rows_dropped_missing
    if n + removed + missing > 0 and missing / (n + removed + missing) > HEAVY_MISSING_DROP:
        checks.append(
            AuditCheck(
                name="heavy_missing_data_loss",
                status=CheckStatus.WARNING,
                message=f"{missing} rows ({missing / (n + removed + missing):.0%}) were dropped for missing values.",
            )
        )
    return checks


def run_deterministic_checks(
    *,
    run_status: RunStatus,
    error_code: str | None,
    result: AnalysisResult | None,
    result_error: str | None,
    spec: AnalysisSpecification,
    plan: AnalysisPlan,
    ctx: DatasetContext,
) -> list[AuditCheck]:
    checks: list[AuditCheck] = [
        _check(
            "dataset_exists",
            ctx.dataset_exists and ctx.file_exists,
            "Dataset record and stored file exist.",
            "Dataset record is missing." if not ctx.dataset_exists else "The stored dataset file is missing.",
        )
    ]

    names = [spec.target, spec.predictor, *spec.config.fixed_covariates, *spec.covariates]
    missing = [n for n in dict.fromkeys(names) if n not in ctx.column_types]
    checks.append(
        _check(
            "variables_exist",
            not missing,
            "All selected variables exist in the dataset.",
            f"Variables not found in the dataset: {', '.join(missing)}.",
        )
    )
    if missing:
        checks.append(_skipped("variable_types_compatible", "Skipped: some variables do not exist."))
    else:
        issues = collect_plan_issues(spec.to_plan(plan), ctx.column_types)
        family = METHOD_ANALYSIS_TYPE[spec.model]
        if family != plan.analysis_type:
            issues.append({"message": f"'{spec.model.value}' is a {family.value} method but the plan is a {plan.analysis_type.value} analysis."})
        if family.value == "correlation" and spec.standard_error is not StandardErrorType.CLASSICAL:
            issues.append({"message": "Robust standard errors do not apply to correlation methods."})
        checks.append(
            _check(
                "variable_types_compatible",
                not issues,
                "Variable types are compatible with the statistical method.",
                "; ".join(i["message"] for i in issues),
            )
        )

    executed = run_status in (RunStatus.COMPLETED, RunStatus.AUDITED, RunStatus.REJECTED) and not error_code
    checks.append(
        _check(
            "execution_succeeded",
            executed,
            "The run executed successfully.",
            f"The run did not execute successfully (status={run_status.value}, error={error_code or 'none'}).",
        )
    )
    if result is None:
        checks.append(
            _check("result_present", False, "", result_error or "The run has no stored result.")
        )
        for name in ("p_value_valid", "effect_finite", "sample_size_valid", "confidence_interval_valid", "result_consistent"):
            checks.append(_skipped(name, "Skipped: no result to check."))
        return checks
    checks.append(_check("result_present", True, "A result is stored for this run.", ""))
    checks.extend(_result_checks(result, ctx))
    return checks


def reproducibility_as_check(repro: ReproducibilityCheck) -> AuditCheck:
    status = {
        ReproducibilityStatus.VERIFIED: CheckStatus.PASSED,
        ReproducibilityStatus.MISMATCH: CheckStatus.FAILED,
        ReproducibilityStatus.ERROR: CheckStatus.FAILED,
        ReproducibilityStatus.SKIPPED: CheckStatus.SKIPPED,
    }[repro.status]
    return AuditCheck(name="reproducible", status=status, message=repro.message)


def deterministic_verdict(checks: list[AuditCheck]) -> AuditVerdict:
    if any(c.status is CheckStatus.FAILED for c in checks):
        return AuditVerdict.FAIL
    if any(c.status is CheckStatus.WARNING for c in checks):
        return AuditVerdict.PASS_WITH_WARNING
    return AuditVerdict.PASS


def skipped_reproducibility(message: str) -> ReproducibilityCheck:
    return ReproducibilityCheck(status=ReproducibilityStatus.SKIPPED, message=message)


_COMPARED = ("effect_estimate", "standard_error", "test_statistic", "p_value")


def verify_reproducibility(
    compute: Callable[[pd.DataFrame, AnalysisPlan, ExecutionOptions], AnalysisResult],
    df: pd.DataFrame,
    plan: AnalysisPlan,
    spec: AnalysisSpecification,
    stored: AnalysisResult,
) -> ReproducibilityCheck:
    """Re-run the specification and compare with the stored result (blocking; call in a thread)."""
    try:
        again = compute(df, spec.to_plan(plan), spec.to_options())
    except Exception as exc:
        return ReproducibilityCheck(
            status=ReproducibilityStatus.ERROR,
            message=f"Re-running the specification failed ({type(exc).__name__}: {str(exc)[:200]}).",
        )

    bad: list[str] = []
    worst = 0.0

    def close(name: str, a: float | None, b: float | None) -> None:
        nonlocal worst
        if a is None or b is None:
            if a is not b:
                bad.append(name)
            return
        worst = max(worst, abs(a - b)) if math.isfinite(a - b) else math.inf
        if not math.isclose(a, b, rel_tol=REL_TOL, abs_tol=ABS_TOL):
            bad.append(name)

    for name in _COMPARED:
        close(name, getattr(stored, name), getattr(again, name))
    close("ci_lower", stored.confidence_interval.lower, again.confidence_interval.lower)
    close("ci_upper", stored.confidence_interval.upper, again.confidence_interval.upper)
    for name in ("sample_size", "significant", "direction"):
        if getattr(stored, name) != getattr(again, name):
            bad.append(name)

    if bad:
        return ReproducibilityCheck(
            status=ReproducibilityStatus.MISMATCH,
            message=f"Re-running gave different values for: {', '.join(bad)}.",
            mismatched_fields=bad,
            max_abs_difference=None if math.isinf(worst) else worst,
        )
    return ReproducibilityCheck(
        status=ReproducibilityStatus.VERIFIED,
        message="Re-running the specification reproduced the stored result.",
        max_abs_difference=worst,
    )
