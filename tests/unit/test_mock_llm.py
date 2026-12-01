import pytest

from app.schemas.analysis import AnalysisPlan
from app.schemas.audit import LLMAuditReview
from app.schemas.profile import ColumnProfile
from app.services.analysis_planner import AnalysisPlanner
from app.services.mock_llm import MockLLMClient


def _col(name, kind="numeric", unique=100, **kw):
    return ColumnProfile.model_validate(dict(
        name=name, position=0, inferred_type=kind, pandas_dtype="float64", non_null_count=100, missing_count=0,
        missing_pct=0.0, unique_count=unique, is_constant=False, **kw))  # fmt: skip


NUM = dict(numeric=dict(count=100, mean=1, std=1, min=0, q1=0, median=1, q3=2, max=3, iqr_lower_bound=-3, iqr_upper_bound=5, outlier_count=0, outlier_pct=0))
COLUMNS = [
    _col("advertising_spend", **NUM), _col("price", **NUM), _col("foot_traffic", **NUM), _col("sales", **NUM),
    _col("region", "categorical", unique=4, categorical=dict(top_values=[])), _col("order_id", unique=100, **NUM),
]


async def _plan(question):
    return await AnalysisPlanner(MockLLMClient()).create_plan(question, COLUMNS, 100)


async def test_matches_columns_from_the_question():
    p = await _plan("Does advertising spend significantly affect sales?")
    assert (p.predictor_variables, p.target_variable) == (["advertising_spend"], "sales")
    assert p.method.value == "multiple_linear_regression" and "order_id" not in p.covariates
    assert set(p.covariates) <= {"price", "foot_traffic", "region"} and p.covariates


@pytest.mark.parametrize("q", ["Is sales affected by price?", "Is sales driven by price?"])
async def test_reversed_phrasing(q):
    p = await _plan(q)
    assert (p.predictor_variables, p.target_variable) == (["price"], "sales")


async def test_single_mention_and_correlation():
    p = await _plan("What drives sales?")
    assert p.target_variable == "sales" and p.predictor_variables[0] != "sales"
    c = await _plan("Is price correlated with sales?")
    assert c.method.value == "pearson_correlation" and c.covariates == []


async def test_plans_pass_the_real_validation():
    for q in ["How does foot traffic influence sales?", "Does price impact advertising spend?", "anything at all here"]:
        assert isinstance(await _plan(q), AnalysisPlan)


async def test_review_is_a_valid_structured_pass_that_admits_it_is_a_mock():
    raw = await MockLLMClient().generate_structured(system="", user="", tool_name="submit_audit_review", tool_description="", input_schema={})
    review = LLMAuditReview.model_validate(raw)
    assert review.verdict.value == "PASS" and "Mock" in review.summary


async def test_optional_simulated_latency(monkeypatch):
    slept = []

    async def fake(d):
        slept.append(d)

    monkeypatch.setattr("app.services.mock_llm.asyncio.sleep", fake)
    await MockLLMClient(2.5).generate_structured(system="", user="", tool_name="submit_audit_review", tool_description="", input_schema={})
    await MockLLMClient().generate_structured(system="", user="", tool_name="submit_audit_review", tool_description="", input_schema={})
    assert slept == [2.5]
