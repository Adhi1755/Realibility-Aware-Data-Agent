import pytest

from app.core.exceptions import InsufficientSpecificationsError, MultiverseConfigError
from app.schemas.analysis import AnalysisPlan
from app.schemas.multiverse import MultiverseConfig
from app.schemas.profile import ColumnType
from app.schemas.specification import AnalysisSpecification, OutlierStrategy, StandardErrorType
from app.services.specification_generator import (
    baseline_hash,
    generate_specifications,
    resolve_run_limits,
)
from app.services.specification_validator import collect_specification_issues
from tests.fakes import plan_dict

TYPES = {
    "sales": ColumnType.NUMERIC,
    "advertising": ColumnType.NUMERIC,
    "age": ColumnType.NUMERIC,
    "income": ColumnType.NUMERIC,
    "price": ColumnType.NUMERIC,
    "region": ColumnType.CATEGORICAL,
    "launched": ColumnType.DATETIME,
}


def _plan(**kw) -> AnalysisPlan:
    kw = {"method": "multiple_linear_regression", "covariates": ["age", "income"], **kw}
    return AnalysisPlan.model_validate(plan_dict(**kw))


def _gen(plan=None, max_runs=30, min_runs=1, **cfg):
    return generate_specifications(
        plan or _plan(), TYPES, MultiverseConfig(**cfg), max_runs=max_runs, min_runs=min_runs
    )


def test_default_grid_is_covariate_sets_x_outliers_x_standard_errors():
    res = _gen()
    # {}, {age}, {income}, {age,income} x (none, iqr, winsorize) x (classical, HC3)
    assert len(res.specifications) == 24 and res.report.candidates == 24 and not res.report.truncated
    assert {frozenset(s.covariates) for s in res.specifications} == {
        frozenset(), frozenset({"age"}), frozenset({"income"}), frozenset({"age", "income"})
    }
    assert {s.outlier_strategy for s in res.specifications} == {
        OutlierStrategy.NONE, OutlierStrategy.IQR_FILTER, OutlierStrategy.WINSORIZE
    }
    assert {s.standard_error for s in res.specifications} == {StandardErrorType.CLASSICAL, StandardErrorType.HC3}


def test_baseline_is_first_and_models_are_derived():
    res = _gen()
    first = res.specifications[0]
    assert first.spec_hash == baseline_hash(_plan())
    assert first.covariates == ["age", "income"] and first.outlier_strategy is OutlierStrategy.NONE
    for s in res.specifications:
        expected = "simple_linear_regression" if not s.covariates else "multiple_linear_regression"
        assert s.model.value == expected


def test_no_duplicate_specifications():
    # duplicate candidates / permutations of the same set must collapse
    res = _gen(candidate_covariates=["income", "age", "age"])
    hashes = [s.spec_hash for s in res.specifications]
    assert len(hashes) == len(set(hashes)) == 24
    a = AnalysisSpecification(model="multiple_linear_regression", target="sales", predictor="advertising", covariates=["age", "income"])
    b = AnalysisSpecification(model="multiple_linear_regression", target="sales", predictor="advertising", covariates=["income", "age"])
    assert a.spec_hash == b.spec_hash


def test_strategy_params_ignored_in_hash_when_irrelevant():
    base = dict(model="simple_linear_regression", target="sales", predictor="advertising")
    a = AnalysisSpecification(**base, config={"winsor_lower": 0.01})
    b = AnalysisSpecification(**base, config={"winsor_lower": 0.10})
    assert a.spec_hash == b.spec_hash  # outlier_strategy = none
    c = AnalysisSpecification(**base, outlier_strategy="winsorize", config={"winsor_lower": 0.01})
    d = AnalysisSpecification(**base, outlier_strategy="winsorize", config={"winsor_lower": 0.10})
    assert c.spec_hash != d.spec_hash


def test_every_generated_specification_is_valid():
    plan = _plan()
    for s in _gen().specifications:
        assert collect_specification_issues(s, plan, TYPES, ["age", "income"]) == []
    assert _gen().report.skipped_invalid == 0


def test_max_runs_caps_and_keeps_baseline_and_is_deterministic():
    plan = _plan(covariates=["age", "income", "price"])
    full = _gen(plan, max_runs=1000)
    assert full.report.candidates == 48
    capped = _gen(plan, max_runs=30)
    assert len(capped.specifications) == 30 and capped.report.truncated and capped.report.candidates == 48
    assert capped.specifications[0].spec_hash == baseline_hash(plan)
    assert [s.spec_hash for s in capped.specifications] == [s.spec_hash for s in _gen(plan, max_runs=30).specifications]
    assert len(_gen(plan, max_runs=5).specifications) == 5
    assert len(_gen(plan, max_runs=1).specifications) == 1


def test_covariate_set_size_cap_still_includes_plan_covariates():
    plan = _plan(covariates=["age", "income", "price"])
    res = _gen(plan, max_runs=1000, max_covariate_set_size=1)
    sets = {frozenset(s.covariates) for s in res.specifications}
    assert frozenset({"age", "income", "price"}) in sets  # baseline kept
    assert frozenset({"age", "income"}) not in sets


def test_min_runs_enforced():
    with pytest.raises(InsufficientSpecificationsError) as exc:
        _gen(min_runs=50)
    assert exc.value.details["generated"] == 24


def test_run_limit_resolution():
    assert resolve_run_limits(MultiverseConfig(), 30, 4, 200) == (30, 4)
    assert resolve_run_limits(MultiverseConfig(max_runs=10, min_runs=2), 30, 4, 200) == (10, 2)
    with pytest.raises(MultiverseConfigError):
        resolve_run_limits(MultiverseConfig(max_runs=500), 30, 4, 200)
    with pytest.raises(MultiverseConfigError):
        resolve_run_limits(MultiverseConfig(max_runs=3, min_runs=5), 30, 4, 200)


def test_simple_regression_plan_without_covariates():
    res = _gen(_plan(method="simple_linear_regression", covariates=[]))
    assert len(res.specifications) == 6  # 3 outlier strategies x 2 SE types
    assert all(s.model.value == "simple_linear_regression" for s in res.specifications)


def test_candidate_covariates_extend_pool():
    res = _gen(_plan(method="simple_linear_regression", covariates=[]), candidate_covariates=["age", "region"])
    assert res.report.covariate_pool == ["age", "region"]
    assert {tuple(s.covariates) for s in res.specifications} >= {(), ("age",), ("region",), ("age", "region")}


def test_correlation_plan_varies_method_and_outliers_only():
    plan = AnalysisPlan.model_validate(
        plan_dict(analysis_type="correlation", method="pearson_correlation")
    )
    res = _gen(plan, candidate_covariates=["age"])
    assert len(res.specifications) == 6  # (pearson, spearman) x 3 outlier strategies
    assert {s.model.value for s in res.specifications} == {"pearson_correlation", "spearman_correlation"}
    assert all(s.standard_error is StandardErrorType.CLASSICAL and not s.covariates for s in res.specifications)
    assert res.report.notes


def test_fixed_extra_predictors_stay_in_every_specification():
    plan = _plan(predictor_variables=["advertising", "price"], covariates=["age"])
    res = _gen(plan)
    assert all(s.config.fixed_covariates == ["price"] for s in res.specifications)
    assert all(s.model.value == "multiple_linear_regression" for s in res.specifications)
    assert len(res.specifications) == 12  # {}, {age} x 3 x 2


@pytest.mark.parametrize(
    "candidate,code",
    [("ghost", "unknown_column"), ("sales", "role_conflict"), ("advertising", "role_conflict"), ("launched", "type_mismatch")],
)
def test_invalid_candidate_covariates_rejected(candidate, code):
    with pytest.raises(MultiverseConfigError) as exc:
        _gen(candidate_covariates=[candidate])
    assert exc.value.details[0]["code"] == code
