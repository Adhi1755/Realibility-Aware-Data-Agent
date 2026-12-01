import numpy as np
import pandas as pd
import pytest

from app.schemas.analysis import AnalysisPlan, ConfidenceInterval, Direction, RunStatus
from app.schemas.audit import AuditVerdict, CheckStatus, ReproducibilityStatus, worst_verdict
from app.schemas.profile import ColumnType
from app.services.analysis_executor import execute_analysis
from app.services.audit_checks import (
    DatasetContext,
    deterministic_verdict,
    reproducibility_as_check,
    run_deterministic_checks,
    verify_reproducibility,
)
from tests.fakes import plan_dict
from tests.helpers import make_result, make_spec

PLAN = AnalysisPlan.model_validate(plan_dict())
TYPES = {"sales": ColumnType.NUMERIC, "advertising": ColumnType.NUMERIC, "age": ColumnType.NUMERIC, "region": ColumnType.CATEGORICAL}
CTX = DatasetContext(dataset_exists=True, file_exists=True, row_count=100, column_types=TYPES)


def _run(result="auto", spec=None, status=RunStatus.COMPLETED, error_code=None, ctx=CTX, result_error=None):
    res = make_result() if result == "auto" else result
    checks = run_deterministic_checks(
        run_status=status, error_code=error_code, result=res, result_error=result_error,
        spec=spec or make_spec(), plan=PLAN, ctx=ctx,
    )  # fmt: skip
    return {c.name: c for c in checks}, deterministic_verdict(checks)


def _failed(checks):
    return {n for n, c in checks.items() if c.status is CheckStatus.FAILED}


def test_clean_run_passes_every_check():
    checks, verdict = _run()
    assert verdict is AuditVerdict.PASS and not _failed(checks)
    assert {"dataset_exists", "variables_exist", "variable_types_compatible", "execution_succeeded", "result_present",
            "p_value_valid", "effect_finite", "sample_size_valid", "confidence_interval_valid"} <= set(checks)  # fmt: skip


def test_dataset_missing():
    ctx = DatasetContext(False, False, 0, {})
    assert "dataset_exists" in _failed(_run(ctx=ctx)[0])
    ctx = DatasetContext(True, False, 100, TYPES)
    assert "dataset_exists" in _failed(_run(ctx=ctx)[0])


def test_missing_variables_fail_and_skip_type_check():
    checks, verdict = _run(spec=make_spec(covariates=["ghost"]))
    assert verdict is AuditVerdict.FAIL and "variables_exist" in _failed(checks) and "ghost" in checks["variables_exist"].message
    assert checks["variable_types_compatible"].status is CheckStatus.SKIPPED


def test_incompatible_types_fail():
    checks, verdict = _run(spec=make_spec(covariates=["region", "age"], model="simple_linear_regression"))
    assert "variable_types_compatible" in _failed(checks) and verdict is AuditVerdict.FAIL
    checks, _ = _run(spec=make_spec(se="HC3", model="pearson_correlation"))
    assert "variable_types_compatible" in _failed(checks)


@pytest.mark.parametrize("status,code", [(RunStatus.FAILED, "zero_variance"), (RunStatus.FAILED, None), (RunStatus.QUEUED, None)])
def test_execution_failure_is_a_deterministic_failure(status, code):
    checks, verdict = _run(result=None, status=status, error_code=code)
    assert verdict is AuditVerdict.FAIL
    assert {"execution_succeeded", "result_present"} <= _failed(checks)
    assert checks["p_value_valid"].status is CheckStatus.SKIPPED


def test_error_code_on_completed_status_fails():
    assert "execution_succeeded" in _failed(_run(error_code="boom")[0])


def test_malformed_stored_result():
    checks, verdict = _run(result=None, result_error="The stored result is malformed.")
    assert verdict is AuditVerdict.FAIL and "malformed" in checks["result_present"].message


@pytest.mark.parametrize("p", [float("nan"), -0.1, 1.5, float("inf")])
def test_invalid_p_values(p):
    assert "p_value_valid" in _failed(_run(make_result(p=p))[0])


@pytest.mark.parametrize("effect", [float("nan"), float("inf")])
def test_non_finite_effect(effect):
    assert "effect_finite" in _failed(_run(make_result(effect=effect))[0])


def test_negative_standard_error():
    r = make_result()
    r = r.model_copy(update={"standard_error": -1.0})
    assert "effect_finite" in _failed(_run(r)[0])


@pytest.mark.parametrize("n", [0, 3, 101])
def test_invalid_sample_sizes(n):
    assert "sample_size_valid" in _failed(_run(make_result(n=n))[0])


def test_invalid_confidence_intervals():
    base = make_result(effect=2.0, se=0.5)
    flipped = base.model_copy(update={"confidence_interval": ConfidenceInterval(lower=3.0, upper=1.0, level=0.95)})
    outside = base.model_copy(update={"confidence_interval": ConfidenceInterval(lower=2.5, upper=3.0, level=0.95)})
    nan = base.model_copy(update={"confidence_interval": ConfidenceInterval(lower=float("nan"), upper=3.0, level=0.95)})
    bad_level = base.model_copy(update={"confidence_interval": ConfidenceInterval(lower=1.0, upper=3.0, level=0.80)})
    for r in (flipped, outside, nan, bad_level):
        assert "confidence_interval_valid" in _failed(_run(r)[0])


def test_inconsistent_flags():
    r = make_result(effect=2.0, p=0.001).model_copy(update={"significant": False})
    assert "result_consistent" in _failed(_run(r)[0])
    r = make_result(effect=2.0, p=0.001).model_copy(update={"direction": Direction.NEGATIVE})
    assert "result_consistent" in _failed(_run(r)[0])


def test_warnings_give_pass_with_warning():
    checks, verdict = _run(make_result(n=20))
    assert verdict is AuditVerdict.PASS_WITH_WARNING and checks["small_sample"].status is CheckStatus.WARNING
    heavy = make_result(n=60).model_copy(update={"rows_dropped_outliers": 40})
    assert _run(heavy)[1] is AuditVerdict.PASS_WITH_WARNING
    lossy = make_result(n=60).model_copy(update={"rows_dropped_missing": 40})
    assert _run(lossy)[1] is AuditVerdict.PASS_WITH_WARNING


def test_verdict_ordering():
    assert worst_verdict(AuditVerdict.PASS, AuditVerdict.FAIL) is AuditVerdict.FAIL
    assert worst_verdict(AuditVerdict.PASS, AuditVerdict.PASS_WITH_WARNING) is AuditVerdict.PASS_WITH_WARNING
    assert worst_verdict(AuditVerdict.PASS, AuditVerdict.PASS) is AuditVerdict.PASS


# ---- reproducibility
@pytest.fixture
def df():
    rng = np.random.default_rng(1)
    x = rng.uniform(0, 10, 60)
    return pd.DataFrame({"advertising": x, "sales": 2 * x + rng.normal(size=60)})


def _stored(df):
    spec = make_spec()
    return spec, execute_analysis(df, spec.to_plan(PLAN), spec.to_options())


def test_reproducible_run_is_verified(df):
    spec, stored = _stored(df)
    out = verify_reproducibility(execute_analysis, df, PLAN, spec, stored)
    assert out.status is ReproducibilityStatus.VERIFIED and out.max_abs_difference == 0.0
    assert reproducibility_as_check(out).status is CheckStatus.PASSED


def test_non_reproducible_run_is_a_mismatch(df):
    spec, stored = _stored(df)

    def drifting(d, plan, options):
        r = execute_analysis(d, plan, options)
        return r.model_copy(update={"effect_estimate": r.effect_estimate * 1.01, "sample_size": r.sample_size - 1})

    out = verify_reproducibility(drifting, df, PLAN, spec, stored)
    assert out.status is ReproducibilityStatus.MISMATCH
    assert {"effect_estimate", "sample_size"} <= set(out.mismatched_fields) and out.max_abs_difference > 0
    check = reproducibility_as_check(out)
    assert check.status is CheckStatus.FAILED and deterministic_verdict([check]) is AuditVerdict.FAIL


def test_rerun_exception_is_reported(df):
    spec, stored = _stored(df)

    def broken(*_):
        raise RuntimeError("cannot run again")

    out = verify_reproducibility(broken, df, PLAN, spec, stored)
    assert out.status is ReproducibilityStatus.ERROR and "RuntimeError" in out.message
    assert reproducibility_as_check(out).status is CheckStatus.FAILED


def test_tiny_float_noise_is_tolerated(df):
    spec, stored = _stored(df)

    def noisy(d, plan, options):
        r = execute_analysis(d, plan, options)
        return r.model_copy(update={"effect_estimate": r.effect_estimate * (1 + 1e-12)})

    assert verify_reproducibility(noisy, df, PLAN, spec, stored).status is ReproducibilityStatus.VERIFIED
