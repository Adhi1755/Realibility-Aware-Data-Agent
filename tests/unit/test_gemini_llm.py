import asyncio
import json
from types import SimpleNamespace

import pytest

from app.core.config import Settings
from app.core.exceptions import LLMError, LLMNotConfiguredError
from app.schemas.analysis import AnalysisPlan
from app.schemas.audit import LLMAuditReview
from app.services.gemini_llm import GeminiLLMClient, _Throttle, to_gemini_schema
from app.services.llm import inline_json_schema_refs
from tests.fakes import plan_dict, review_dict


class ApiErr(Exception):
    def __init__(self, status_code, retry_after=None):
        super().__init__(f"status {status_code}")
        self.status_code = status_code
        self.response = SimpleNamespace(headers={"retry-after": str(retry_after)} if retry_after else {})


class FakeSDK:
    """Stands in for google.genai.Client: scripted results/exceptions for aio.interactions.create."""

    def __init__(self, *results):
        self.results, self.calls = list(results), []
        self.aio = SimpleNamespace(interactions=SimpleNamespace(create=self._create))

    async def _create(self, **kwargs):
        self.calls.append(kwargs)
        item = self.results.pop(0) if len(self.results) > 1 else self.results[0]
        if isinstance(item, Exception):
            raise item
        return SimpleNamespace(output_text=item)


def _call(client, schema=None):
    return client.generate_structured(system="sys", user="usr", tool_name="t", tool_description="desc", input_schema=schema or {"type": "object"})


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    slept = []

    async def fake(delay):
        slept.append(delay)

    monkeypatch.setattr("app.services.gemini_llm.asyncio.sleep", fake)
    return slept


# ---- schema conversion
def _no_keys(node, banned):
    if isinstance(node, dict):
        assert not (set(node) & banned), set(node) & banned
        for v in node.values():
            _no_keys(v, banned)
    elif isinstance(node, list):
        for v in node:
            _no_keys(v, banned)


@pytest.mark.parametrize("model", [AnalysisPlan, LLMAuditReview])
def test_real_schemas_become_gemini_compatible(model):
    out = to_gemini_schema(inline_json_schema_refs(model.model_json_schema()))
    _no_keys(out, {"title", "default", "$defs", "$ref", "exclusiveMinimum", "exclusiveMaximum"})
    assert out["type"] == "object" and set(out["required"]) >= {"verdict"} if model is LLMAuditReview else True
    if model is AnalysisPlan:
        assert out["properties"]["method"]["enum"] == [
            "pearson_correlation", "spearman_correlation", "simple_linear_regression", "multiple_linear_regression",
        ]
        assert out["properties"]["predictor_variables"]["minItems"] == 1
        assert out["properties"]["hypothesis"]["properties"]["null"]["type"] == "string"
    else:
        assert out["properties"]["verdict"]["enum"] == ["PASS", "PASS_WITH_WARNING", "FAIL"]


def test_optional_becomes_nullable_type_array():
    out = to_gemini_schema({"anyOf": [{"type": "string"}, {"type": "null"}], "description": "d", "title": "T"})
    assert out == {"type": ["string", "null"], "description": "d"}
    nested = to_gemini_schema({"type": "object", "properties": {"x": {"anyOf": [{"type": "integer"}, {"type": "null"}]}}, "additionalProperties": False})
    assert nested["properties"]["x"] == {"type": ["integer", "null"]} and nested["additionalProperties"] is False


def test_genuine_unions_are_kept():
    assert to_gemini_schema({"anyOf": [{"type": "string"}, {"type": "integer"}]}) == {"anyOf": [{"type": "string"}, {"type": "integer"}]}


# ---- requests
async def test_request_follows_the_gemini_docs():
    sdk = FakeSDK(json.dumps(plan_dict()))
    c = GeminiLLMClient("k", "gemini-3.8-flash", sdk_client=sdk, thinking_level="low", temperature=0.2, timeout=12)
    out = await _call(c, {"type": "object", "title": "X", "properties": {"a": {"type": "string", "default": "q"}}})
    assert out["target_variable"] == "sales"
    req = sdk.calls[0]
    assert req["model"] == "gemini-3.8-flash" and req["input"] == "usr" and req["store"] is False and req["timeout"] == 12
    assert req["system_instruction"].startswith("sys") and "desc" in req["system_instruction"]
    assert req["response_format"] == {"type": "text", "mime_type": "application/json", "schema": {"type": "object", "properties": {"a": {"type": "string"}}}}
    assert req["generation_config"] == {"thinking_level": "low", "temperature": 0.2}


async def test_generation_config_omitted_when_unset():
    sdk = FakeSDK("{}")
    await _call(GeminiLLMClient("k", "m", sdk_client=sdk, thinking_level=None))
    assert "generation_config" not in sdk.calls[0]


async def test_output_validates_against_the_real_models():
    sdk = FakeSDK(json.dumps(review_dict(verdict="PASS_WITH_WARNING", warnings=["w"])))
    raw = await _call(GeminiLLMClient("k", "m", sdk_client=sdk))
    assert LLMAuditReview.model_validate(raw).warnings == ["w"]


# ---- failures
async def test_not_configured_without_key():
    with pytest.raises(LLMNotConfiguredError):
        await _call(GeminiLLMClient(None, "m"))


@pytest.mark.parametrize("out", ["", "not json", "[1, 2]"])
async def test_empty_or_malformed_output(out):
    with pytest.raises(LLMError):
        await _call(GeminiLLMClient("k", "m", sdk_client=FakeSDK(out)))


@pytest.mark.parametrize("status,needle", [(401, "API key"), (403, "API key"), (404, "was not found"), (400, "invalid"), (429, "rate limit")])
async def test_errors_are_mapped_to_helpful_messages(status, needle):
    c = GeminiLLMClient("k", "gemini-x", sdk_client=FakeSDK(ApiErr(status)), max_retries=0)
    with pytest.raises(LLMError) as exc:
        await _call(c)
    assert needle.lower() in exc.value.message.lower()


async def test_client_errors_are_not_retried(no_sleep):
    sdk = FakeSDK(ApiErr(401))
    with pytest.raises(LLMError):
        await _call(GeminiLLMClient("k", "m", sdk_client=sdk, max_retries=3))
    assert len(sdk.calls) == 1 and no_sleep == []


async def test_rate_limits_and_server_errors_are_retried(no_sleep):
    sdk = FakeSDK(ApiErr(429, retry_after=7), ApiErr(503), '{"ok": true}')
    out = await _call(GeminiLLMClient("k", "m", sdk_client=sdk, max_retries=3))
    assert out == {"ok": True} and len(sdk.calls) == 3
    assert any(6.9 < d <= 7.0 for d in no_sleep) and any(d >= 3.5 for d in no_sleep)  # honours Retry-After, then exponential backoff


async def test_gives_up_after_max_retries():
    sdk = FakeSDK(ApiErr(429))
    with pytest.raises(LLMError):
        await _call(GeminiLLMClient("k", "m", sdk_client=sdk, max_retries=2))
    assert len(sdk.calls) == 3


async def test_network_errors_without_status_are_retried():
    sdk = FakeSDK(ConnectionError("boom"), '{"ok": 1}')
    assert await _call(GeminiLLMClient("k", "m", sdk_client=sdk, max_retries=1)) == {"ok": 1}


# ---- throttle + settings
async def test_throttle_spaces_requests(monkeypatch):
    t = _Throttle(rpm=600)  # 0.1 s apart
    waits = []

    async def rec(d):
        waits.append(d)

    monkeypatch.setattr("app.services.gemini_llm.asyncio.sleep", rec)
    for _ in range(3):
        await t.wait()
    assert len(waits) == 2  # the first call is immediate; the next two are spaced 0.1 s apart
    assert waits[0] == pytest.approx(0.1, abs=0.03) and waits[1] == pytest.approx(0.2, abs=0.03)
    assert _Throttle(None).interval == 0


async def test_a_rate_limit_backs_off_all_concurrent_callers(monkeypatch):
    waits = []

    async def rec(d):
        waits.append(d)

    monkeypatch.setattr("app.services.gemini_llm.asyncio.sleep", rec)
    t = _Throttle(None)
    t.penalize(5.0)  # one caller hit a 429 ...
    await asyncio.gather(t.wait(), t.wait(), t.wait())  # ... everyone else waits for the same gate
    assert len(waits) == 3 and all(4.9 < w <= 5.0 for w in waits)


def test_settings_resolve_provider_models(monkeypatch):
    s = Settings(_env_file=None, gemini_api_key="k")
    assert (s.llm_provider, s.planner_model, s.auditor_model, s.llm_configured) == ("gemini", "gemini-3.5-flash-lite", "gemini-3.5-flash-lite", True)
    assert Settings(_env_file=None, llm_provider="gemini").llm_configured is False
    s = Settings(_env_file=None, gemini_api_key="k", llm_model="gemini-3.8-flash", auditor_llm_model="gemini-3.5-flash-lite")
    assert (s.planner_model, s.auditor_model) == ("gemini-3.8-flash", "gemini-3.5-flash-lite")
    a = Settings(_env_file=None, llm_provider="anthropic", anthropic_api_key="x")
    assert a.planner_model == "claude-sonnet-5-5" and a.llm_configured
    assert Settings(_env_file=None, llm_provider="mock").planner_model == "mock-llm"


def test_blank_values_in_env_example_do_not_break_settings(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("LLM_REQUESTS_PER_MINUTE=\nGEMINI_API_KEY=\nGEMINI_THINKING_LEVEL=\nANTHROPIC_API_KEY=\n")
    s = Settings(_env_file=str(env))
    assert s.llm_requests_per_minute is None and s.gemini_api_key is None and s.llm_configured is False


class QuotaErr(ApiErr):
    def __init__(self, retry_after, message):
        super().__init__(429, retry_after)
        self.body = {"error": {"message": message, "code": "too_many_requests"}}


async def test_exhausted_daily_quota_fails_fast_with_googles_message(no_sleep):
    sdk = FakeSDK(QuotaErr(72573, "Rate limit exceeded for model m (limit: 20 requests per day on Free Tier)."))
    with pytest.raises(LLMError) as exc:
        await _call(GeminiLLMClient("k", "m", sdk_client=sdk, max_retries=5))
    assert len(sdk.calls) == 1 and no_sleep == []  # did not wait ~20 hours
    assert "20 requests per day" in exc.value.message and "rate limit" in exc.value.message.lower()


async def test_short_per_minute_limits_are_waited_out(no_sleep):
    sdk = FakeSDK(QuotaErr(48, "limit: 15 requests per minute"), '{"ok": 1}')
    assert await _call(GeminiLLMClient("k", "m", sdk_client=sdk, max_retries=2)) == {"ok": 1}
    assert any(47 < d <= 48 for d in no_sleep)
