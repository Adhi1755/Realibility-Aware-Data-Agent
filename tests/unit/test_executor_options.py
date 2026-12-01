import numpy as np
import pandas as pd
import pytest

from app.core.exceptions import PlanValidationError
from app.schemas.analysis import AnalysisPlan
from app.schemas.specification import ExecutionOptions
from app.services.analysis_executor import execute_analysis
from tests.fakes import plan_dict


def _plan(**kw):
    return AnalysisPlan.model_validate(plan_dict(**kw))


@pytest.fixture
def df():
    rng = np.random.default_rng(3)
    x = rng.uniform(1, 10, 100)
    y = 5 + 2 * x + rng.normal(0, 1, 100) * (0.3 + x / 4)  # heteroskedastic
    d = pd.DataFrame({"advertising": x, "sales": y, "dummy": rng.integers(0, 2, 100)})
    d.loc[0, "sales"] = 500.0  # extreme outlier
    return d


def test_default_options_equal_no_options(df):
    a = execute_analysis(df, _plan()).model_dump()
    assert a == execute_analysis(df, _plan(), ExecutionOptions()).model_dump()
    assert a["outlier_strategy"] == "none" and a["standard_error_type"] == "classical"


def test_hc3_changes_se_not_estimate(df):
    classical = execute_analysis(df, _plan())
    hc3 = execute_analysis(df, _plan(), ExecutionOptions(standard_error="HC3"))
    assert hc3.effect_estimate == pytest.approx(classical.effect_estimate)
    assert hc3.standard_error != pytest.approx(classical.standard_error)
    assert hc3.standard_error_type == "HC3" and hc3.p_value != classical.p_value


def test_iqr_filter_removes_outlier_rows(df):
    res = execute_analysis(df, _plan(), ExecutionOptions(outlier_strategy="iqr_filter"))
    assert res.rows_dropped_outliers >= 1 and res.sample_size == 100 - res.rows_dropped_outliers
    assert res.effect_estimate == pytest.approx(2, abs=0.5)
    assert any("outliers" in w for w in res.warnings)


def test_winsorize_keeps_rows_and_modifies_values(df):
    res = execute_analysis(df, _plan(), ExecutionOptions(outlier_strategy="winsorize"))
    assert res.sample_size == 100 and res.rows_dropped_outliers == 0 and res.values_modified_outliers > 0
    raw = execute_analysis(df, _plan())
    assert abs(res.effect_estimate - 2) < abs(raw.effect_estimate - 2)  # outlier influence reduced


def test_zscore_filter(df):
    res = execute_analysis(df, _plan(), ExecutionOptions(outlier_strategy="zscore_filter"))
    assert res.rows_dropped_outliers >= 1


def test_binary_columns_are_never_trimmed(df):
    p = _plan(method="multiple_linear_regression", covariates=["dummy"])
    res = execute_analysis(df, p, ExecutionOptions(outlier_strategy="iqr_filter"))
    assert res.sample_size >= 90  # dummy (0/1) did not cause mass deletion


def test_input_dataframe_not_mutated(df):
    before = df.copy()
    execute_analysis(df, _plan(), ExecutionOptions(outlier_strategy="winsorize"))
    pd.testing.assert_frame_equal(df, before)


def test_correlation_rejects_robust_se(df):
    plan = _plan(analysis_type="correlation", method="pearson_correlation")
    with pytest.raises(PlanValidationError):
        execute_analysis(df, plan, ExecutionOptions(standard_error="HC3"))
    res = execute_analysis(df, plan, ExecutionOptions(outlier_strategy="iqr_filter"))
    assert res.rows_dropped_outliers >= 1
