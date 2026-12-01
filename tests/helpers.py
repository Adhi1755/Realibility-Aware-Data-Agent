"""Builders for DB-free reliability/sensitivity tests."""

from uuid import uuid4

from app.schemas.analysis import AnalysisResult, ConfidenceInterval, Direction, RunStatus
from app.schemas.audit import AuditVerdict
from app.schemas.specification import AnalysisSpecification
from app.services.run_records import RunRecord


def make_result(effect=2.0, p=0.001, se=0.5, n=100, alpha=0.05, **kw) -> AnalysisResult:
    sig = p < alpha
    return AnalysisResult(
        method="multiple_linear_regression", analysis_type="regression", target_variable="sales",
        predictor_variables=["advertising"], covariates=[], primary_predictor="advertising",
        effect_measure="regression_coefficient", effect_estimate=effect, standard_error=se,
        test_statistic=effect / se if se else None, p_value=p,
        confidence_interval=ConfidenceInterval(lower=effect - 1.96 * se, upper=effect + 1.96 * se, level=1 - alpha),
        alpha=alpha, significant=sig,
        direction=Direction.POSITIVE if effect > 0 else Direction.NEGATIVE if effect < 0 else Direction.NONE,
        sample_size=n, rows_dropped_missing=0, **kw,
    )  # fmt: skip


def make_spec(covariates=(), outlier="none", se="classical", model=None) -> AnalysisSpecification:
    model = model or ("multiple_linear_regression" if covariates else "simple_linear_regression")
    return AnalysisSpecification(
        model=model, target="sales", predictor="advertising", covariates=list(covariates),
        outlier_strategy=outlier, standard_error=se,
    )  # fmt: skip


def make_record(
    index=0, *, effect=2.0, p=0.001, stderr=0.5, spec=None, verdict=AuditVerdict.PASS, result="auto",
    status=None, baseline=False, **spec_kw,
) -> RunRecord:  # fmt: skip
    res = make_result(effect, p, stderr) if result == "auto" else result
    if status is None:
        status = RunStatus.AUDITED if verdict is not AuditVerdict.FAIL else RunStatus.REJECTED
    return RunRecord(
        run_id=uuid4(), run_index=index, is_baseline=baseline, run_status=status,
        spec=spec or make_spec(**spec_kw), result=res, verdict=verdict,
        reasons=["failed"] if verdict is AuditVerdict.FAIL else [],
    )  # fmt: skip
