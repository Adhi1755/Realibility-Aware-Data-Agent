import pytest
from pydantic import ValidationError

from app.core.exceptions import PlanValidationError
from app.schemas.analysis import AnalysisPlan
from app.schemas.profile import ColumnType
from app.schemas.specification import AnalysisSpecification
from app.services.specification_validator import collect_specification_issues, validate_specification
from tests.fakes import plan_dict

TYPES = {
    "sales": ColumnType.NUMERIC, "advertising": ColumnType.NUMERIC, "age": ColumnType.NUMERIC,
    "income": ColumnType.NUMERIC, "region": ColumnType.CATEGORICAL, "launched": ColumnType.DATETIME,
}  # fmt: skip
PLAN = AnalysisPlan.model_validate(
    plan_dict(method="multiple_linear_regression", covariates=["age", "income"])
)
ALLOWED = ["age", "income"]


def _spec(**kw) -> AnalysisSpecification:
    base = dict(model="multiple_linear_regression", target="sales", predictor="advertising", covariates=["age"])
    return AnalysisSpecification(**{**base, **kw})


def _codes(spec):
    return {i["code"] for i in collect_specification_issues(spec, PLAN, TYPES, ALLOWED)}


def test_valid_spec():
    validate_specification(_spec(), PLAN, TYPES, ALLOWED)


def test_unknown_columns_rejected():
    assert "unknown_column" in _codes(_spec(target="revenue"))
    assert "unknown_column" in _codes(_spec(predictor="adspend"))
    assert "unknown_column" in _codes(_spec(covariates=["ghost"]))


def test_variable_type_rules():
    assert "type_mismatch" in _codes(_spec(target="region"))
    assert "type_mismatch" in _codes(_spec(covariates=["launched"]))


def test_method_compatibility():
    assert "wrong_variable_count" in _codes(_spec(covariates=[]))  # multiple needs >= 2 terms
    assert "covariates_not_supported" in _codes(_spec(model="simple_linear_regression"))
    assert "model_family_changed" in _codes(_spec(model="pearson_correlation", covariates=[]))


def test_correlation_with_robust_se_rejected():
    plan = AnalysisPlan.model_validate(plan_dict(analysis_type="correlation", method="pearson_correlation"))
    spec = AnalysisSpecification(
        model="spearman_correlation", target="sales", predictor="advertising", standard_error="HC3"
    )
    codes = {i["code"] for i in collect_specification_issues(spec, plan, TYPES, [])}
    assert "se_not_applicable" in codes


def test_cannot_change_fixed_roles_or_use_unlisted_covariates():
    assert "target_changed" in _codes(_spec(target="age", covariates=["income"]))
    assert "predictor_changed" in _codes(_spec(predictor="age", covariates=["income"]))
    assert "covariate_not_allowed" in _codes(_spec(covariates=["region"]))
    assert "fixed_covariates_changed" in _codes(_spec(config={"fixed_covariates": ["age"]}))


def test_duplicate_variables_rejected():
    assert "duplicate_variable" in _codes(_spec(covariates=["age", "age"]))


def test_validate_raises_with_all_issues():
    with pytest.raises(PlanValidationError) as exc:
        validate_specification(_spec(target="x", covariates=["ghost"]), PLAN, TYPES, ALLOWED)
    assert len(exc.value.details) >= 2


def test_schema_level_invalid_specifications():
    with pytest.raises(ValidationError):
        _spec(outlier_strategy="delete_everything")
    with pytest.raises(ValidationError):
        _spec(standard_error="HC9")
    with pytest.raises(ValidationError):
        _spec(model="random_forest")
    with pytest.raises(ValidationError):
        _spec(code="import os")  # unknown field
    with pytest.raises(ValidationError):
        _spec(config={"winsor_lower": 0.4, "winsor_upper": 0.3})
