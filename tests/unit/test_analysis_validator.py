import pytest

from app.core.exceptions import PlanValidationError
from app.schemas.analysis import AnalysisPlan
from app.schemas.profile import ColumnType
from app.services.analysis_validator import collect_plan_issues, validate_plan
from tests.fakes import plan_dict

TYPES = {
    "sales": ColumnType.NUMERIC,
    "advertising": ColumnType.NUMERIC,
    "price": ColumnType.NUMERIC,
    "region": ColumnType.CATEGORICAL,
    "promo": ColumnType.BOOLEAN,
    "launched": ColumnType.DATETIME,
}


def _codes(**overrides):
    plan = AnalysisPlan.model_validate(plan_dict(**overrides))
    return {(i["field"], i["code"]) for i in collect_plan_issues(plan, TYPES)}


def test_valid_plan_passes():
    validate_plan(AnalysisPlan.model_validate(plan_dict()), TYPES)


def test_nonexistent_columns_rejected():
    assert ("target_variable", "unknown_column") in _codes(target_variable="revenue")
    assert ("predictor_variables", "unknown_column") in _codes(predictor_variables=["adspend"])
    assert ("covariates", "unknown_column") in _codes(
        method="multiple_linear_regression", covariates=["ghost"]
    )


def test_unknown_column_error_lists_all_issues():
    plan = AnalysisPlan.model_validate(plan_dict(target_variable="x", predictor_variables=["y"]))
    with pytest.raises(PlanValidationError) as exc:
        validate_plan(plan, TYPES)
    assert len(exc.value.details) == 2


def test_method_and_analysis_type_mismatch():
    assert ("method", "method_type_mismatch") in _codes(analysis_type="correlation")


def test_invalid_method_value_rejected_by_schema():
    with pytest.raises(ValueError):
        AnalysisPlan.model_validate(plan_dict(method="random_forest"))
    with pytest.raises(ValueError):
        AnalysisPlan.model_validate(plan_dict(analysis_type="clustering"))


def test_categorical_target_rejected():
    assert ("target_variable", "type_mismatch") in _codes(target_variable="region")


def test_correlation_requires_numeric_predictor_and_no_covariates():
    base = {"analysis_type": "correlation", "method": "pearson_correlation"}
    assert ("predictor_variables", "type_mismatch") in _codes(**base, predictor_variables=["promo"])
    assert ("predictor_variables", "type_mismatch") in _codes(**base, predictor_variables=["region"])
    assert ("covariates", "covariates_not_supported") in _codes(**base, covariates=["price"])
    assert ("predictor_variables", "wrong_variable_count") in _codes(
        **base, predictor_variables=["advertising", "price"]
    )


def test_regression_shape_rules():
    assert ("covariates", "covariates_not_supported") in _codes(covariates=["price"])
    assert ("predictor_variables", "wrong_variable_count") in _codes(
        method="multiple_linear_regression"
    )
    assert not _codes(
        method="multiple_linear_regression", covariates=["price", "region", "promo"]
    )


def test_regression_predictor_types():
    assert ("predictor_variables", "type_mismatch") in _codes(predictor_variables=["region"])
    assert not _codes(predictor_variables=["promo"])
    assert ("covariates", "type_mismatch") in _codes(
        method="multiple_linear_regression", covariates=["launched"]
    )


def test_duplicate_variable_roles():
    assert ("predictor_variables", "duplicate_variable") in _codes(predictor_variables=["sales"])
