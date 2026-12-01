import json
from types import SimpleNamespace

import pytest

from app.core.exceptions import LLMError, LLMNotConfiguredError, PlanValidationError
from app.schemas.profile import ColumnProfile
from app.services.analysis_planner import SYSTEM_PROMPT, AnalysisPlanner, build_user_prompt
from app.services.llm import AnthropicLLMClient, inline_json_schema_refs
from tests.fakes import FakeLLM, plan_dict


def _col(name, kind, **extra):
    base = dict(
        name=name, position=0, inferred_type=kind, pandas_dtype="float64", non_null_count=10,
        missing_count=0, missing_pct=0.0, unique_count=10, is_constant=False,
    )  # fmt: skip
    return ColumnProfile.model_validate({**base, **extra})


@pytest.fixture
def columns():
    num = dict(count=10, mean=5.0, std=1.0, min=1.0, q1=2.0, median=5.0, q3=8.0, max=9.0,
               iqr_lower_bound=-7.0, iqr_upper_bound=17.0, outlier_count=0, outlier_pct=0.0)  # fmt: skip
    return [
        _col("sales", "numeric", numeric=num),
        _col("advertising", "numeric", numeric=num),
        _col("region", "categorical", categorical={"top_values": [{"value": "north", "count": 5}]}),
    ]


async def test_returns_validated_plan(columns):
    llm = FakeLLM(plan_dict())
    plan = await AnalysisPlanner(llm).create_plan("Does advertising affect sales?", columns, 10)
    assert plan.target_variable == "sales" and plan.method.value == "simple_linear_regression"
    assert len(llm.calls) == 1


async def test_prompt_contains_schema_question_and_forces_tool(columns):
    llm = FakeLLM(plan_dict())
    await AnalysisPlanner(llm).create_plan("Does advertising affect sales?", columns, 10)
    call = llm.calls[0]
    assert "Does advertising affect sales?" in call["user"]
    schema = json.loads(call["user"].split("<dataset_schema>")[1].split("</dataset_schema>")[0])
    assert [c["name"] for c in schema["columns"]] == ["sales", "advertising", "region"]
    assert schema["columns"][2]["top_values"] == ["north"]
    assert call["system"] == SYSTEM_PROMPT and call["tool_name"] == "submit_analysis_plan"
    assert "$ref" not in json.dumps(call["input_schema"])
    assert set(call["input_schema"]["required"]) >= {"target_variable", "method", "hypothesis"}


def test_user_prompt_excludes_raw_rows(columns):
    assert "row_count" in build_user_prompt("q?", columns, 10)


async def test_repairs_invalid_column_on_second_attempt(columns):
    llm = FakeLLM(plan_dict(predictor_variables=["adspend"]), plan_dict())
    plan = await AnalysisPlanner(llm, max_attempts=2).create_plan("q?", columns, 10)
    assert plan.predictor_variables == ["advertising"]
    assert len(llm.calls) == 2
    assert "adspend" in llm.calls[1]["user"] and "does not exist" in llm.calls[1]["user"]


async def test_gives_up_with_validation_error_after_max_attempts(columns):
    llm = FakeLLM(plan_dict(target_variable="revenue"))
    with pytest.raises(PlanValidationError) as exc:
        await AnalysisPlanner(llm, max_attempts=2).create_plan("q?", columns, 10)
    assert len(llm.calls) == 2
    assert exc.value.details[0]["code"] == "unknown_column"


async def test_invalid_method_for_types_rejected(columns):
    llm = FakeLLM(plan_dict(target_variable="region"))
    with pytest.raises(PlanValidationError) as exc:
        await AnalysisPlanner(llm, max_attempts=1).create_plan("q?", columns, 10)
    assert exc.value.details[0]["code"] == "type_mismatch"


async def test_unknown_method_is_malformed_llm_output(columns):
    llm = FakeLLM(plan_dict(method="neural_network"))
    with pytest.raises(LLMError):
        await AnalysisPlanner(llm, max_attempts=1).create_plan("q?", columns, 10)


async def test_extra_fields_rejected(columns):
    llm = FakeLLM({**plan_dict(), "python_code": "import os"})
    with pytest.raises(LLMError):
        await AnalysisPlanner(llm, max_attempts=1).create_plan("q?", columns, 10)


async def test_llm_errors_propagate(columns):
    with pytest.raises(LLMError):
        await AnalysisPlanner(FakeLLM(LLMError("down"))).create_plan("q?", columns, 10)


def test_inline_refs_removes_defs():
    schema = inline_json_schema_refs(
        {"$defs": {"E": {"type": "string", "enum": ["a"]}}, "properties": {"x": {"$ref": "#/$defs/E"}}}
    )
    assert schema == {"properties": {"x": {"type": "string", "enum": ["a"]}}}


class _Messages:
    def __init__(self, content):
        self.content, self.kwargs = content, None

    async def create(self, **kwargs):
        self.kwargs = kwargs
        return SimpleNamespace(content=self.content)


async def test_anthropic_client_extracts_forced_tool_input():
    client = AnthropicLLMClient("k", "m")
    msgs = _Messages([SimpleNamespace(type="tool_use", name="t", input={"a": 1})])
    client._client = SimpleNamespace(messages=msgs)
    out = await client.generate_structured(system="s", user="u", tool_name="t", tool_description="d", input_schema={})
    assert out == {"a": 1}
    assert msgs.kwargs["tool_choice"] == {"type": "tool", "name": "t"}


async def test_anthropic_client_errors():
    client = AnthropicLLMClient("k", "m")
    client._client = SimpleNamespace(messages=_Messages([SimpleNamespace(type="text", text="hi")]))
    with pytest.raises(LLMError):
        await client.generate_structured(system="s", user="u", tool_name="t", tool_description="d", input_schema={})
    with pytest.raises(LLMNotConfiguredError):
        await AnthropicLLMClient(None, "m").generate_structured(
            system="s", user="u", tool_name="t", tool_description="d", input_schema={}
        )
