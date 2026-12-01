"""Narration from computed results, and the consistency check that stops prose from contradicting them."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.engine.executor import fmt
from app.engine.plan import Aggregation, Operation, QueryPlan
from app.engine.record import Result

_NUMBER = re.compile(r"(?<![\w.\-−])[-−]?\d[\d,]*(?:\.\d+)?%?")
_PERIOD = re.compile(r"\b\d{4}-(?:\d{2}(?:-\d{2})?|Q[1-4])\b")
_SUPERLATIVE = re.compile(
    r"(?P<name>[^.;:\n]+?)\s+(?:had|has|is|was|recorded|shows?|showed|came out with)\s+the\s+(?P<kind>highest|lowest|largest|smallest|greatest|most|fewest|least)\b",
    re.I,
)
_UP = re.compile(r"\b(increase[ds]?|rose|rise[sn]?|grew|grow(?:th|n|s)?|went up|up from|higher)\b", re.I)
_DOWN = re.compile(r"\b(decrease[ds]?|fell|fall(?:s|en)?|declined?|dropped?|went down|down from|lower|shrank)\b", re.I)
_CAUSAL = re.compile(r"\b(caus(?:e|es|ed|ing)|because of|due to|leads? to|led to|results? in|drives?|driven by|proves?|proved)\b", re.I)
_HIGH = {"highest", "largest", "greatest", "most"}


@dataclass(frozen=True)
class Inconsistency:
    code: str
    message: str

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message}


def _numbers_in(value: Any, out: set[float]) -> None:
    if isinstance(value, bool) or value is None:
        return
    if isinstance(value, (int, float)):
        out.add(float(value))
    elif isinstance(value, dict):
        for v in value.values():
            _numbers_in(v, out)
    elif isinstance(value, (list, tuple)):
        for v in value:
            _numbers_in(v, out)


def _allowed_numbers(result: Result, accounting: dict[str, Any], plan: QueryPlan | None = None) -> set[float]:
    nums: set[float] = set()
    if plan is not None:  # conditions the user set (e.g. 'revenue ≥ 200') may be restated
        for f in plan.filters:
            _numbers_in(f.value, nums)
        _numbers_in(plan.limit, nums)
    if result.headline:
        _numbers_in(result.headline.value, nums)
    if result.table:
        for row in result.table.rows:
            _numbers_in(row, nums)
    _numbers_in(result.extra, nums)
    _numbers_in(accounting, nums)
    extra_derived = set()
    for n in list(nums):  # percentages shown as 0-100 or fractions
        extra_derived.add(n * 100)
    return nums | extra_derived


def _parse(token: str) -> float | None:
    t = token.replace("−", "-").replace(",", "").rstrip("%")
    try:
        return float(t)
    except ValueError:
        return None


def _matches(prose_value: float, truth: set[float], decimals: int) -> bool:
    """A prose figure matches if it equals a result figure rounded to the number of decimals written."""
    tol = 0.5 * 10 ** (-decimals) + 1e-9
    return any(abs(prose_value - t) <= tol + abs(t) * 1e-9 for t in truth)


def extra_labels(result: Result) -> list[str]:
    out: list[str] = []
    for key in ("first", "last", "peak", "trough"):
        if isinstance(result.extra.get(key), dict):
            out.append(str(result.extra[key].get("period")))
    return out


def check_explanation(text: str, result: Result, accounting: dict[str, Any], plan: QueryPlan | None = None) -> list[Inconsistency]:
    """Compare prose with the computed result. Empty list = consistent. Conservative by design: any figure
    that appears nowhere in the result object, a wrong winner/loser, or a wrong direction is flagged."""
    problems: list[Inconsistency] = []
    truth = _allowed_numbers(result, accounting, plan)
    labels = {str(r[0]) for r in (result.table.rows if result.table else [])}
    for m in _PERIOD.finditer(text):
        if m.group() not in labels and not any(m.group() in str(x) for x in (extra_labels(result))):
            problems.append(Inconsistency("period_not_in_result", f"The text mentions period {m.group()}, which is not in the computed result."))
    stripped = _PERIOD.sub(" ", text)
    for m in _NUMBER.finditer(stripped):
        value = _parse(m.group())
        if value is None:
            continue
        decimals = len(m.group().rstrip("%").split(".")[1]) if "." in m.group() else 0
        # 0/1/95/100 are structural words ("95% CI", "no", "100%"), not claims about the data
        if value in (0.0, 1.0, 95.0, 100.0) or _matches(value, truth, decimals):
            continue
        if stripped[max(0, m.start() - 2): m.start()].strip() == "<" and any(0 <= t < value for t in truth):
            continue  # "p < 0.0001" is a bound, true when a result figure is below it
        problems.append(Inconsistency("number_not_in_result", f"The text states {m.group()}, which does not appear in the computed result."))

    extra = result.extra
    for m in _SUPERLATIVE.finditer(text):
        name = m.group("name").strip().strip("*_`'\"").lower()
        kind = m.group("kind").lower()
        high = kind in _HIGH
        target = (extra.get("highest") if high else extra.get("lowest")) if "highest" in extra else None
        if target is None and "top" in extra and high:
            target = {"group": extra["top"]["value"]}
        if target is None:
            continue
        truth_name = str(target["group"]).lower()
        if truth_name not in name and name not in truth_name:
            problems.append(Inconsistency(
                "wrong_category",
                f"The text says '{m.group('name').strip()}' has the {kind} value, but the computed result says '{target['group']}'.",
            ))

    if "change" in extra and extra["change"] is not None:
        up, down = bool(_UP.search(text)), bool(_DOWN.search(text))
        if extra["change"] > 0 and down and not up:
            problems.append(Inconsistency("wrong_direction", "The text describes a decrease, but the computed change is an increase."))
        if extra["change"] < 0 and up and not down:
            problems.append(Inconsistency("wrong_direction", "The text describes an increase, but the computed change is a decrease."))
    if "r" in extra and extra.get("r") is not None:
        r = extra["r"]
        if r > 0 and re.search(r"\bnegative\b", text, re.I) and not re.search(r"\bpositive\b", text, re.I):
            problems.append(Inconsistency("wrong_direction", "The text reports a negative association, but r is positive."))
        if r < 0 and re.search(r"\bpositive\b", text, re.I) and not re.search(r"\bnegative\b", text, re.I):
            problems.append(Inconsistency("wrong_direction", "The text reports a positive association, but r is negative."))
        if not extra.get("significant") and re.search(r"\b(statistically significant|significant(?:ly)? (?:correlat|associat|related))", text, re.I) and not re.search(r"\bnot (?:statistically )?significant", text, re.I):
            problems.append(Inconsistency("overclaim", "The text claims statistical significance, but the p-value is not below 0.05."))
        if _CAUSAL.search(text) and not re.search(r"\b(not|cannot|can't|does not|doesn't)\b[^.]*\b(caus|show)", text, re.I):
            problems.append(Inconsistency("causal_claim", "A correlation cannot support causal wording."))
    return problems


def _agg_phrase(plan: QueryPlan) -> str:
    a = plan.aggregation
    assert a is not None
    if plan.metric is None:
        return "number of rows"
    return {"sum": f"total {plan.metric}", "mean": f"average {plan.metric}", "median": f"median {plan.metric}", "min": f"minimum {plan.metric}",
            "max": f"maximum {plan.metric}", "count": f"count of {plan.metric}", "nunique": f"number of distinct {plan.metric}"}[a.value]


def _filter_phrase(plan: QueryPlan) -> str:
    if not plan.filters:
        return ""
    from app.engine.executor import describe_filter

    return " (filters: " + "; ".join(describe_filter(f) for f in plan.filters) + ")"


def narrate(plan: QueryPlan, result: Result, accounting: dict[str, Any]) -> str:
    """Deterministic plain-language answer built only from the result object."""
    ex = result.extra
    flt = _filter_phrase(plan)
    op = plan.operation
    if op is Operation.AGGREGATE:
        assert result.headline
        return f"The {_agg_phrase(plan)} is {result.headline.display}{flt}."
    if op is Operation.GROUP_AGGREGATE:
        assert plan.group_by
        hi, lo = ex["highest"], ex["lowest"]
        what = _agg_phrase(plan)
        if ex["group_count"] == 1:
            return f"There is a single {plan.group_by} group, {hi['group']}, with {what} of {fmt(hi['value'])}{flt}."
        asc = ex["sort"] == "asc"
        sentence = (f"{lo['group']} had the lowest {what}: {fmt(lo['value'])}{flt}." if asc
                    else f"{hi['group']} had the highest {what}: {fmt(hi['value'])}{flt}.")
        if ex.get("tied_for_highest", 1) > 1 and not asc:
            sentence += f" ({ex['tied_for_highest']} groups tie for the highest value; the first alphabetically is shown.)"
        other = f" The lowest was {lo['group']} ({fmt(lo['value'])})." if not asc else f" The highest was {hi['group']} ({fmt(hi['value'])})."
        return sentence + other + f" Compared across {ex['group_count']} {plan.group_by} groups."
    if op is Operation.TIME_AGGREGATE:
        f, l = ex["first"], ex["last"]
        s = f"{_agg_phrase(plan).capitalize()} per {ex['grain']} ran from {f['period']} to {l['period']} ({ex['period_count']} periods){flt}. "
        if ex["change"] is None:
            return s + "Only one period is available, so no trend can be described."
        verb = "rose" if ex["change"] > 0 else "fell" if ex["change"] < 0 else "was unchanged"
        pct = f" ({ex['change_pct']:+.1f}%)" if ex.get("change_pct") is not None else ""
        move = f"from {fmt(f['value'])} to {fmt(l['value'])}" if ex["change"] != 0 else f"at {fmt(f['value'])}"
        s += f"From the first to the last period it {verb} {move}{pct}. "
        s += f"The peak was {ex['peak']['period']} ({fmt(ex['peak']['value'])})."
        return s
    if op is Operation.MISSING_VALUES:
        if result.headline.value == 0:  # type: ignore[union-attr]
            return f"No missing values were found in {ex['columns_checked']} column(s) across {fmt(ex['rows_considered'])} rows{flt}."
        return (f"{result.headline.display} cells are missing across {ex['columns_checked']} column(s) and {fmt(ex['rows_considered'])} rows{flt}; "  # type: ignore[union-attr]
                f"{ex['columns_with_missing']} column(s) have gaps, most in {ex['worst']}.")
    if op is Operation.DUPLICATES:
        if ex["duplicate_rows"] == 0:
            return f"No duplicate rows were found among {fmt(ex['rows_considered'])} rows{flt}."
        return (f"{fmt(ex['duplicate_rows'])} of {fmt(ex['rows_considered'])} rows ({ex['duplicate_pct']:.2f}%) repeat an earlier row{flt}, "
                f"in {fmt(ex['groups'])} group(s) of identical rows.")
    if op is Operation.DATASET_INFO:
        return f"The dataset has {fmt(ex['row_count'])} rows and {ex['column_count']} columns."
    if op is Operation.DISTRIBUTION:
        if ex["kind"] == "numeric":
            s = ex["stats"]
            sd = f", standard deviation {fmt(s['std'])}" if s["std"] is not None else ""
            return (f"{plan.metric} has {fmt(s['count'])} valid values: median {fmt(s['median'])}, mean {fmt(s['mean'])}{sd}, "
                    f"ranging from {fmt(s['min'])} to {fmt(s['max'])}{flt}.")
        if ex["kind"] == "datetime":
            return f"{plan.metric} spans {fmt(ex['span_days'])} days, from {ex['earliest'][:10]} to {ex['latest'][:10]}{flt}."
        return (f"{plan.metric} has {ex['distinct']} distinct value(s) among {fmt(ex['count'])} rows; "
                f"the most common is {ex['top']['value']} ({fmt(ex['top']['count'])} rows){flt}.")
    if op is Operation.COMPARE_GROUP:
        g = ex["group"]
        if ex["notable"] == 0:
            return (f"Comparing {g} with the other {plan.group_by} groups on {ex['tested']} other factor(s), nothing stands out after correcting for multiple comparisons, "
                    "so this data does not point to a clear reason. These are associations in the data, not causes.")
        parts = []
        for f in ex["findings"][:3]:
            unit = "%" if f["kind"] == "share %" else ""
            parts.append(f"{f['factor']} is {f['direction']} ({fmt(f['in_group'])}{unit} vs {fmt(f['elsewhere'])}{unit} elsewhere, effect size {f['effect']:+.2f})")
        return (f"In {g}, " + "; ".join(parts) + f". {ex['notable']} of {ex['tested']} factors differ notably after correcting for multiple comparisons. "
                "These are differences between groups, not proof of what causes the result.")
    if op is Operation.CORRELATION:
        a, b = ex["variables"]
        direction = "positive" if ex["r"] > 0 else "negative"
        sig = ("is statistically significant at the 0.05 level" if ex["significant"]
               else "is not statistically significant at the 0.05 level")
        ci = f" (95% CI {ex['ci95'][0]:.3f} to {ex['ci95'][1]:.3f})" if ex.get("ci95") else ""
        return (f"{a} and {b} show a {ex['strength']} {direction} {ex['method']} association (r = {ex['r']:.3f}{ci}, n = {ex['n']}); "
                f"it {sig} (p {'< 0.0001' if ex['p_value'] < 0.0001 else '= ' + format(ex['p_value'], '.4f')}). This describes association only and does not show that one causes the other.")
    return ""


def select_explanation(
    candidates: list[tuple[str, str]], plan: QueryPlan, result: Result, accounting: dict[str, Any]
) -> tuple[str, str, list[dict[str, Any]]]:
    """Pick the first candidate prose that is consistent with the result; the deterministic narration is always
    last. Returns (text, source, rejected). If even the deterministic narration is inconsistent, text is empty."""
    rejected: list[dict[str, Any]] = []
    for source, text in candidates + [("deterministic", narrate(plan, result, accounting))]:
        problems = check_explanation(text, result, accounting, plan)
        if not problems:
            return text, source, rejected
        rejected.append({"source": source, "problems": [p.as_dict() for p in problems]})
    return "", "none", rejected
