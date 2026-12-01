"""Deterministic stand-in for the LLM, enabled with LLM_MODE=mock (local demos and manual testing without an API key).

It matches column names mentioned in the question and proposes a regression; its audit review always passes
and says so. It exists ONLY to exercise the product end to end - it is not an analyst. Its output goes through
exactly the same validation as real LLM output.
"""

import asyncio
import json
import re
from typing import Any

PLANNER_TOOL = "submit_analysis_plan"
AUDIT_TOOL = "submit_audit_review"
INTERPRET_TOOL = "submit_query_interpretation"

_REVERSED = re.compile(r"\b(affected by|influenced by|driven by|depends? on|explained by|predicted by|determined by)\b")
_TARGET_FIRST = re.compile(r"\b(what|which)\b.*\b(drives?|determines?|affects?|influences?|predicts?|explains?)\b|\bdrivers? of\b")
_CORRELATION = re.compile(r"\b(correlat\w*|associat\w*|related|relationship)\b")


def _is_identifier(name: str) -> bool:
    n = name.lower()
    return n in {"id", "index", "row", "row_id"} or n.endswith("_id") or n.startswith("id_")


def _section(prompt: str, tag: str) -> str:
    m = re.search(rf"<{tag}>\n(.*?)\n</{tag}>", prompt, re.S)
    return m.group(1) if m else ""


def _mentions(question: str, columns: list[dict]) -> list[dict]:
    q = question.lower()
    found = []
    for c in columns:
        for variant in {c["name"].lower(), c["name"].lower().replace("_", " ")}:
            i = q.find(variant)
            if i >= 0:
                found.append((i, c))
                break
    return [c for _, c in sorted(found, key=lambda t: t[0])]


def mock_plan(user_prompt: str) -> dict[str, Any]:
    question = _section(user_prompt, "question")
    schema = json.loads(_section(user_prompt, "dataset_schema") or "{}")
    columns = schema.get("columns", [])
    numeric = [c for c in columns if c["type"] == "numeric" and not _is_identifier(c["name"])]
    mentioned = [c for c in _mentions(question, numeric)]
    q = question.lower()

    if len(mentioned) >= 2:
        first, second = mentioned[0], mentioned[1]
        predictor, target = (second, first) if _REVERSED.search(q) else (first, second)
    elif len(mentioned) == 1:
        only = mentioned[0]
        others = [c for c in numeric if c["name"] != only["name"]]
        if _TARGET_FIRST.search(q) or _REVERSED.search(q):
            target, predictor = only, (others[0] if others else only)
        else:
            predictor, target = only, (others[-1] if others else only)
    else:
        predictor, target = (numeric[0], numeric[-1]) if numeric else ({"name": "?"}, {"name": "?"})

    used = {predictor["name"], target["name"]}
    covariates: list[str] = []
    if not _CORRELATION.search(q):
        pool = [c for c in columns if c["name"] not in used and (c["type"] in ("numeric", "boolean") or (c["type"] == "categorical" and 2 <= c["unique_values"] <= 6))]
        pool = [c for c in pool if not _is_identifier(c["name"])]
        covariates = [c["name"] for c in pool[:3]]

    if _CORRELATION.search(q):
        analysis_type, method = "correlation", "pearson_correlation"
    else:
        analysis_type = "regression"
        method = "multiple_linear_regression" if covariates else "simple_linear_regression"

    p, t = predictor["name"], target["name"]
    return {
        "target_variable": t,
        "predictor_variables": [p],
        "covariates": covariates,
        "analysis_type": analysis_type,
        "method": method,
        "hypothesis": {
            "null": f"There is no association between {p} and {t}.",
            "alternative": f"{p} is associated with {t}.",
        },
        "assumptions": ["Observations are independent", "The relationship is approximately linear", "Residuals are roughly homoscedastic and normal"],
        "rationale": "Mock planner (no LLM): variables were matched from column names mentioned in the question.",
    }


def mock_review() -> dict[str, Any]:
    return {
        "verdict": "PASS",
        "methodological_appropriateness": "Mock mode: no language-model review was performed.",
        "variable_usage": "Mock mode: not assessed.",
        "statistical_reasoning": "Mock mode: not assessed. Deterministic checks and the reproducibility re-run still ran.",
        "warnings": [],
        "summary": "Mock auditor (no LLM): deterministic checks decide this verdict.",
    }


class MockLLMClient:
    model = "mock-llm"

    def __init__(self, delay_seconds: float = 0.0) -> None:
        self.delay_seconds = delay_seconds  # simulate a slow provider (e.g. to see the progress UI)

    async def generate_structured(
        self, *, system: str, user: str, tool_name: str, tool_description: str, input_schema: dict[str, Any]
    ) -> dict[str, Any]:
        if self.delay_seconds:
            await asyncio.sleep(self.delay_seconds)
        if tool_name == INTERPRET_TOOL:
            from app.engine.intent import SchemaView, interpret_rules  # local import: engine depends on the LLM boundary

            schema = SchemaView.from_json(json.loads(_section(user, "dataset_schema") or "{}"))
            return interpret_rules(_section(user, "question"), schema).model_dump(mode="json", exclude_none=True)
        return mock_plan(user) if tool_name == PLANNER_TOOL else mock_review()
