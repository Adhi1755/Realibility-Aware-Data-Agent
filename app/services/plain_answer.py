"""Plain-language answer to the user's question. Pure and deterministic: no DB, no LLM.

Every sentence is assembled from numbers the engines already computed (primary result, reliability report,
sensitivity report), so the prose can never disagree with the figures next to it. It deliberately states
*association*, never cause: the data cannot prove why something happened.
"""

from __future__ import annotations

from app.schemas.analysis import AnalysisResult, Direction
from app.schemas.reliability import Conclusion, ReliabilityReport, SensitivityReport

_LEVEL_PHRASE = {
    "VERY_HIGH": "very confident",
    "HIGH": "fairly confident",
    "MODERATE": "only moderately confident",
    "LOW": "not very confident",
    "VERY_LOW": "not confident at all",
}
_FACTOR_PHRASE = {
    "covariates": "which other factors are taken into account",
    "outlier_strategy": "how unusual values are handled",
    "standard_error": "the way uncertainty is estimated",
    "model": "the type of model used",
}
_CONSTANT_TERMS = {"const", "intercept", "Intercept"}


def _name(column: str) -> str:
    return column.replace("_", " ").strip()


def _num(x: float) -> str:
    return f"{x:,.3g}" if abs(x) < 1000 else f"{x:,.0f}"


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _strength(r: float) -> str:
    a = abs(r)
    for limit, word in ((0.1, "a negligible"), (0.3, "a weak"), (0.5, "a moderate"), (0.7, "a strong")):
        if a < limit:
            return word
    return "a very strong"


def _direct_answer(result: AnalysisResult, conclusion: Conclusion | None) -> str:
    p, t = _name(result.primary_predictor), _name(result.target_variable)
    if conclusion is Conclusion.POSITIVE:
        return f"Yes. In this data, higher {p} goes together with higher {t}."
    if conclusion is Conclusion.NEGATIVE:
        return f"Yes, but the other way round. In this data, higher {p} goes together with lower {t}."
    return f"There is no clear evidence that {p} is related to {t} in this data."


def _size_sentence(result: AnalysisResult, report: ReliabilityReport, conclusion: Conclusion | None) -> str | None:
    if conclusion is Conclusion.INSIGNIFICANT:
        return None
    p, t = _name(result.primary_predictor), _name(result.target_variable)
    e = report.effect
    if result.effect_measure == "regression_coefficient":
        move = "higher" if result.effect_estimate > 0 else "lower"
        text = f"Each extra unit of {p} goes with {_num(abs(result.effect_estimate))} {move} {t}"
        if result.covariates:
            text += f", after allowing for {_join([_name(c) for c in result.covariates])}"
        text += "."
        if e is not None and e.minimum != e.maximum:
            text += f" Across all the analyses I ran, that figure stayed between {_num(e.minimum)} and {_num(e.maximum)}."
        return text
    return f"The link between them is {_strength(result.effect_estimate)} one (correlation {result.effect_estimate:+.2f})."


def _fit_sentence(result: AnalysisResult) -> str | None:
    fit = result.model_fit
    if fit is None:
        return None
    share = max(0.0, fit.adj_r_squared) * 100
    t = _name(result.target_variable)
    if share < 1:
        return f"The factors in the model explain almost none of the ups and downs in {t}, so most of what drives it is not in this data."
    return f"Together, the factors in the model explain about {share:.0f}% of the ups and downs in {t}."


def _other_drivers(result: AnalysisResult) -> str | None:
    """Other significant terms in the primary model: what else moves the outcome."""
    rows = [
        c for c in (result.coefficients or [])
        if c.term not in _CONSTANT_TERMS and c.term != result.primary_predictor and c.p_value < result.alpha
    ]  # fmt: skip
    if not rows:
        return None
    rows.sort(key=lambda c: c.p_value)
    t = _name(result.target_variable)
    parts = [f"{_name(c.term)} ({'higher' if c.estimate > 0 else 'lower'} {t} when it is higher)" for c in rows[:3]]
    return f"Other things that also line up with {t} here: {_join(parts)}."


def _confidence_sentence(report: ReliabilityReport, supporting: int) -> str:
    level = _LEVEL_PHRASE.get(report.classification.value, "unsure")
    if report.valid_runs == 0:
        return "I could not get a trustworthy result from any version of this analysis."
    if supporting == report.valid_runs:
        agree = f"all {report.valid_runs} versions of the analysis reach the same conclusion"
    else:
        agree = f"{supporting} of {report.valid_runs} versions of the analysis reach this conclusion"
    return f"I am {level} in this answer: {agree} (reliability {report.reliability_score:.0f} out of 100)."


def _sensitivity_sentence(report: ReliabilityReport, sensitivity: SensitivityReport | None) -> str | None:
    if report.reliability_score >= 85 and not (sensitivity and sensitivity.conclusion_flips):
        return None
    factor = report.main_sensitivity_factor
    if factor and factor in _FACTOR_PHRASE:
        text = f"The answer shifts the most depending on {_FACTOR_PHRASE[factor]}, so treat the exact size with some caution."
        if sensitivity and sensitivity.conclusion_flips:
            text += f" In {len(sensitivity.conclusion_flips)} version(s) the conclusion actually flipped."
        return text
    return None


def build_plain_answer(
    *,
    result: AnalysisResult | None,
    report: ReliabilityReport,
    supporting_runs: int,
    sensitivity: SensitivityReport | None = None,
) -> list[str]:
    """Short paragraphs, in reading order: the answer, its size, what else matters, how sure, and the caveat.

    When nothing valid was produced the paragraphs explain that, and what to try next, instead of staying silent.
    """
    if report.valid_runs == 0 or result is None:
        return [
            "I could not give you a trustworthy answer to this question. Every version of the analysis I tried either failed "
            "to run or did not pass the independent checks.",
            "This usually means the columns involved have too many missing values, too little variation, or too few rows. "
            "Try the Data readiness view to clean the columns involved, or ask about a different pair of columns.",
        ]
    conclusion = report.dominant_conclusion
    paragraphs = [
        " ".join(s for s in (_direct_answer(result, conclusion), _size_sentence(result, report, conclusion)) if s),
        " ".join(s for s in (_other_drivers(result), _fit_sentence(result)) if s),
        " ".join(s for s in (_confidence_sentence(report, supporting_runs), _sensitivity_sentence(report, sensitivity)) if s),
    ]
    if conclusion is not Conclusion.INSIGNIFICANT or result.direction is not Direction.NONE:
        paragraphs.append(
            "A note on cause: this shows that the two move together in your data. It cannot prove that one causes the other; "
            "something outside the dataset could be driving both."
        )
    return [p for p in paragraphs if p]
