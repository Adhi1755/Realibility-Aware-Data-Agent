from typing import Any


class FakeLLM:
    """Scripted LLM: returns queued responses (dicts) or raises queued exceptions, recording calls."""

    model = "fake-model"

    def __init__(self, *responses: Any) -> None:
        self.responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    async def generate_structured(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(kwargs)
        item = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(item, Exception):
            raise item
        return item


def plan_dict(**overrides: Any) -> dict[str, Any]:
    plan = {
        "target_variable": "sales",
        "predictor_variables": ["advertising"],
        "covariates": [],
        "analysis_type": "regression",
        "method": "simple_linear_regression",
        "hypothesis": {
            "null": "Advertising spend has no linear effect on sales.",
            "alternative": "Advertising spend has a linear effect on sales.",
        },
        "assumptions": ["Linearity", "Independent observations", "Homoscedastic, normal residuals"],
        "rationale": "Sales is a numeric outcome and advertising a numeric driver.",
    }
    plan.update(overrides)
    return plan


def review_dict(**overrides: Any) -> dict[str, Any]:
    review = {
        "verdict": "PASS",
        "methodological_appropriateness": "OLS is appropriate for a numeric outcome.",
        "variable_usage": "Predictor and covariates are sensible.",
        "statistical_reasoning": "Coherent.",
        "warnings": [],
        "summary": "No concerns.",
    }
    review.update(overrides)
    return review


class ReviewLLM:
    """Scripted methodological auditor. `fail_when(prompt)` -> True makes it answer FAIL."""

    model = "fake-auditor"

    def __init__(self, fail_when=None, warn_when=None, error: Exception | None = None, raw: Any = None) -> None:
        self.fail_when, self.warn_when, self.error, self.raw = fail_when, warn_when, error, raw
        self.calls: list[dict[str, Any]] = []

    async def generate_structured(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        if self.raw is not None:
            return self.raw
        prompt = kwargs["user"]
        if self.fail_when and self.fail_when(prompt):
            return review_dict(verdict="FAIL", summary="Indefensible specification.", warnings=["bad"])
        if self.warn_when and self.warn_when(prompt):
            return review_dict(verdict="PASS_WITH_WARNING", warnings=["Check outlier handling."])
        return review_dict()
