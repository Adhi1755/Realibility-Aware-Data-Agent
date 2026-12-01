import numpy as np
import pandas as pd
import pytest
from scipy import stats

from app.core.exceptions import AnalysisExecutionError, PlanValidationError
from app.schemas.analysis import AnalysisPlan
from app.services.analysis_executor import execute_analysis
from tests.fakes import plan_dict


@pytest.fixture
def df() -> pd.DataFrame:
    rng = np.random.default_rng(42)
    n = 120
    advertising = rng.uniform(10, 100, n)
    price = rng.uniform(5, 20, n)
    region = rng.choice(["north", "south", "east"], n)
    sales = 50 + 3.0 * advertising - 4.0 * price + (region == "south") * 15 + rng.normal(0, 10, n)
    return pd.DataFrame({"advertising": advertising, "price": price, "region": region, "sales": sales})


def _plan(**kw) -> AnalysisPlan:
    return AnalysisPlan.model_validate(plan_dict(**kw))


def test_simple_regression_recovers_slope(df):
    res = execute_analysis(df, _plan())
    expected = stats.linregress(df["advertising"], df["sales"])
    assert res.effect_estimate == pytest.approx(expected.slope)
    assert res.p_value == pytest.approx(expected.pvalue)
    assert res.standard_error == pytest.approx(expected.stderr)
    assert res.model_fit.r_squared == pytest.approx(expected.rvalue**2)
    assert res.significant and res.direction.value == "positive"
    assert res.sample_size == 120 and res.rows_dropped_missing == 0
    lo, hi = res.confidence_interval.lower, res.confidence_interval.upper
    assert lo < res.effect_estimate < hi and res.confidence_interval.level == pytest.approx(0.95)
    assert [c.term for c in res.coefficients] == ["const", "advertising"]
    assert res.effect_measure == "regression_coefficient"


def test_multiple_regression_with_categorical_covariate(df):
    res = execute_analysis(
        df,
        _plan(
            method="multiple_linear_regression",
            predictor_variables=["advertising"],
            covariates=["price", "region"],
        ),
    )
    terms = [c.term for c in res.coefficients]
    assert terms == ["const", "advertising", "price", "region=north", "region=south"]
    by_term = {c.term: c for c in res.coefficients}
    assert by_term["advertising"].estimate == pytest.approx(3.0, abs=0.3)
    assert by_term["price"].estimate == pytest.approx(-4.0, abs=0.8)
    assert by_term["region=south"].estimate > 5  # east is the reference level
    assert res.effect_estimate == by_term["advertising"].estimate
    assert res.model_fit.adj_r_squared <= res.model_fit.r_squared


def test_pearson_and_spearman_match_scipy(df):
    pear = execute_analysis(df, _plan(analysis_type="correlation", method="pearson_correlation"))
    r, p = stats.pearsonr(df["advertising"], df["sales"])
    assert pear.effect_estimate == pytest.approx(r) and pear.p_value == pytest.approx(p)
    assert pear.confidence_interval.lower < r < pear.confidence_interval.upper
    assert pear.effect_measure == "pearson_r"

    spear = execute_analysis(df, _plan(analysis_type="correlation", method="spearman_correlation"))
    rho, p = stats.spearmanr(df["advertising"], df["sales"])
    assert spear.effect_estimate == pytest.approx(rho) and spear.p_value == pytest.approx(p)
    assert spear.effect_measure == "spearman_rho"


def test_negative_direction_and_non_significant():
    rng = np.random.default_rng(1)
    noise = pd.DataFrame({"advertising": rng.normal(size=40), "sales": rng.normal(size=40)})
    res = execute_analysis(noise, _plan())
    assert not res.significant and res.p_value >= 0.05
    inv = pd.DataFrame({"advertising": np.arange(30.0), "sales": -2 * np.arange(30.0) + rng.normal(size=30)})
    assert execute_analysis(inv, _plan()).direction.value == "negative"


def test_missing_rows_dropped_and_reported(df):
    df = df.copy()
    df.loc[:9, "sales"] = np.nan
    df.loc[10:14, "advertising"] = np.inf
    res = execute_analysis(df, _plan())
    assert res.sample_size == 105 and res.rows_dropped_missing == 15
    assert any("dropped" in w for w in res.warnings)


def test_boolean_predictor_from_strings():
    d = pd.DataFrame({"promo": ["yes", "no"] * 10, "sales": [10.0, 5.0, 12.0, 6.0] * 5})
    res = execute_analysis(d, _plan(predictor_variables=["promo"]))
    assert res.effect_estimate == pytest.approx(
        d.loc[d.promo == "yes", "sales"].mean() - d.loc[d.promo == "no", "sales"].mean()
    )


def test_deterministic(df):
    plan = _plan(method="multiple_linear_regression", covariates=["price"])
    assert execute_analysis(df, plan).model_dump() == execute_analysis(df.copy(), plan).model_dump()


def test_invalid_column_rejected_at_execution(df):
    with pytest.raises(PlanValidationError):
        execute_analysis(df, _plan(predictor_variables=["nope"]))


def test_insufficient_data():
    d = pd.DataFrame({"advertising": [1.0, 2.0, 3.0], "sales": [2.0, 4.0, 7.0]})
    with pytest.raises(AnalysisExecutionError) as exc:
        execute_analysis(d, _plan())
    assert exc.value.details["code"] == "insufficient_data"


def test_zero_variance():
    d = pd.DataFrame({"advertising": [5.0] * 10, "sales": list(range(10))})
    with pytest.raises(AnalysisExecutionError) as exc:
        execute_analysis(d, _plan())
    assert exc.value.details["code"] == "zero_variance"


def test_perfect_collinearity(df):
    df = df.assign(price2=df["price"] * 2)
    with pytest.raises(AnalysisExecutionError) as exc:
        execute_analysis(df, _plan(method="multiple_linear_regression", covariates=["price", "price2"]))
    assert exc.value.details["code"] == "perfect_collinearity"


def test_high_cardinality_categorical_covariate(df):
    df = df.assign(region=[f"r{i}" for i in range(len(df))])
    with pytest.raises(AnalysisExecutionError) as exc:
        execute_analysis(df, _plan(method="multiple_linear_regression", covariates=["region"]))
    assert exc.value.details["code"] == "unsupported_categorical"
