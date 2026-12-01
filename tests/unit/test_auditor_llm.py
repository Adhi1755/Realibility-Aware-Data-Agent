import json

import pytest

from app.core.exceptions import LLMError
from app.schemas.analysis import AnalysisPlan
from app.schemas.audit import AuditVerdict
from app.schemas.profile import ColumnProfile
from app.services.auditor import SYSTEM_PROMPT, MethodologicalAuditor, build_audit_prompt
from tests.fakes import ReviewLLM, plan_dict, review_dict
from tests.helpers import make_result, make_spec

PLAN = AnalysisPlan.model_validate(plan_dict())


def _col(name, kind="numeric"):
    return ColumnProfile.model_validate(dict(
        name=name, position=0, inferred_type=kind, pandas_dtype="float64", non_null_count=10, missing_count=0,
        missing_pct=0.0, unique_count=10, is_constant=False))  # fmt: skip


COLUMNS = [_col("sales"), _col("advertising"), _col("age"), _col("secret_other")]


async def _review(llm):
    return await MethodologicalAuditor(llm).review("Does ads affect sales?", PLAN, make_spec(covariates=["age"]), make_result(), COLUMNS, 100)


async def test_prompt_contains_all_required_context():
    llm = ReviewLLM()
    await _review(llm)
    call = llm.calls[0]
    prompt = call["user"]
    for tag in ("question", "analysis_plan", "specification", "execution_result", "dataset_metadata"):
        assert f"<{tag}>" in prompt
    assert "Does ads affect sales?" in prompt and '"covariates": [\n  "age"' in prompt
    meta = json.loads(prompt.split("<dataset_metadata>")[1].split("</dataset_metadata>")[0])
    assert [c["name"] for c in meta["columns"]] == ["sales", "advertising", "age"]  # only relevant columns
    assert call["system"] == SYSTEM_PROMPT and call["tool_name"] == "submit_audit_review"
    assert set(call["input_schema"]["required"]) >= {"verdict", "warnings", "summary"}
    assert "$ref" not in json.dumps(call["input_schema"])


async def test_structured_output_is_parsed():
    review = await _review(ReviewLLM(raw=review_dict(verdict="PASS_WITH_WARNING", warnings=["w"])))
    assert review.verdict is AuditVerdict.PASS_WITH_WARNING and review.warnings == ["w"]


@pytest.mark.parametrize("raw", [review_dict(verdict="MAYBE"), {**review_dict(), "extra": 1}, {"verdict": "PASS"}])
async def test_malformed_output_rejected(raw):
    with pytest.raises(LLMError):
        await _review(ReviewLLM(raw=raw))


async def test_provider_errors_propagate():
    with pytest.raises(LLMError):
        await _review(ReviewLLM(error=LLMError("down")))


def test_prompt_builder_is_pure():
    a = build_audit_prompt("q?", PLAN, make_spec(), make_result(), COLUMNS, 100)
    assert a == build_audit_prompt("q?", PLAN, make_spec(), make_result(), COLUMNS, 100)
