"""RADA must catch wrong numbers, misleading charts and contradictory prose — and never present them as verified."""

import copy

import pytest

from app.engine import pipeline
from app.engine.executor import execute_plan
from app.engine.explain import check_explanation, narrate, select_explanation
from app.engine.plan import QueryPlan
from app.engine.record import Result
from app.engine.typing_ import infer_types
from app.engine.verifier import verify_computation
from tests.engine import data
from tests.engine.test_ground_truth import DS, failed, run

GROUP = dict(operation="group_aggregate", aggregation="sum", metric="revenue", group_by="channel", include_share=True)


def computed(**plan):
    df, p = data.sales(), QueryPlan(**plan)
    types = infer_types(df)
    return df, p, types, execute_plan(df, p, types)


def names(checks):
    return {c.name for c in checks if not c.passed}


def test_untampered_computation_passes_every_check():
    df, p, t, comp = computed(**GROUP)
    assert not names(verify_computation(df, p, t, comp))


def test_wrong_group_total_is_caught():
    df, p, t, comp = computed(**GROUP)
    comp.result.table.rows[0][1] = 901  # Search total off by one
    comp.result.chart.values[0] = 901
    assert {"group_values_recomputed"} <= names(verify_computation(df, p, t, comp))


def test_wrong_winner_is_caught():
    df, p, t, comp = computed(**GROUP)
    comp.result.extra["highest"] = {"group": "Email", "value": 500}
    assert "highest_is_argmax" in names(verify_computation(df, p, t, comp))


def test_misleading_chart_is_caught():
    df, p, t, comp = computed(**GROUP)
    comp.result.chart.values = list(reversed(comp.result.chart.values))
    assert "chart_matches_table" in names(verify_computation(df, p, t, comp))


def test_broken_sort_order_is_caught():
    df, p, t, comp = computed(**GROUP)
    comp.result.table.rows.reverse()
    comp.result.chart.labels.reverse(), comp.result.chart.values.reverse()
    assert "sorted_as_declared" in names(verify_computation(df, p, t, comp))


def test_row_accounting_mismatch_is_caught():
    df, p, t, comp = computed(**GROUP)
    comp.accounting.rows_used = 11
    assert "row_accounting_reconciles" in names(verify_computation(df, p, t, comp))


def test_wrong_scalar_and_wrong_share_are_caught():
    df, p, t, comp = computed(operation="aggregate", aggregation="mean", metric="revenue")
    comp.result.headline.value = 150.0
    assert "value_recomputed" in names(verify_computation(df, p, t, comp))
    df, p, t, comp = computed(**GROUP)
    comp.result.table.rows[0][3] = 60.0
    assert "shares_use_declared_denominator" in names(verify_computation(df, p, t, comp))


def test_wrong_filter_accounting_and_wrong_trend_and_correlation_are_caught():
    df, p, t, comp = computed(operation="aggregate", aggregation="sum", metric="revenue", filters=[{"column": "cancelled", "op": "eq", "value": False}])
    comp.accounting.rows_after_filters = 12
    assert "filters_recounted" in names(verify_computation(df, p, t, comp))
    df, p, t, comp = computed(operation="time_aggregate", aggregation="sum", metric="revenue", date_column="date", time_grain="month")
    comp.result.extra["change"] = 100  # sign flipped: the real change is -100
    assert "trend_recomputed" in names(verify_computation(df, p, t, comp))
    df, p, t, comp = computed(operation="correlation", columns=["revenue", "orders"])
    comp.result.extra["r"] = 0.2
    assert "coefficient_recomputed" in names(verify_computation(df, p, t, comp))


def test_false_claim_of_insufficient_data_is_caught():
    df, p, t, comp = computed(operation="aggregate", aggregation="sum", metric="revenue")
    comp.result, comp.insufficient_reason = None, "No rows remain after the filters and missing/invalid-value exclusions."
    comp.accounting.rows_used = 0
    comp.accounting.excluded = {"filtered_out": 12}
    assert names(verify_computation(df, p, t, comp)) & {"insufficiency_confirmed", "eligible_rows_recounted"}


def test_pipeline_never_labels_a_tampered_result_verified(monkeypatch):
    real = pipeline.execute_plan

    def wrong(*a, **k):
        comp = real(*a, **k)
        comp.result.headline.value = 1751
        return comp

    monkeypatch.setattr(pipeline, "execute_plan", wrong)
    rec = pipeline.run_pipeline(data.sales(), QueryPlan(operation="aggregate", aggregation="sum", metric="revenue"), dataset=DS, question="q", interpreter={})
    assert rec["status"] == "verification_failed" and rec["result"] is None and rec["result_digest"] is None
    assert rec["explanation"]["text"] == ""
    assert "value_recomputed" in failed(rec)


def test_verifier_crash_becomes_a_failed_check_not_success(monkeypatch):
    from app.engine import verifier

    monkeypatch.setitem(verifier._VERIFIERS, QueryPlan(operation="aggregate", aggregation="count").operation, lambda v: 1 / 0)
    rec = run(data.sales(), operation="aggregate", aggregation="count")
    assert rec["status"] == "verification_failed" and "verifier_completed" in failed(rec)


# ---------------------------------------------------------------- explanation vs result
def result_and_acc(**plan):
    df, p, t, comp = computed(**plan)
    return p, comp.result, comp.accounting.model_dump()


@pytest.mark.parametrize("prose,code", [
    ("Search had the highest total revenue: 950.", "number_not_in_result"),
    ("Email had the highest total revenue: 500.", "wrong_category"),
    ("Search had the lowest total revenue: 900.", "wrong_category"),
])
def test_contradicting_group_prose_is_flagged(prose, code):
    p, res, acc = result_and_acc(**GROUP)
    assert code in {i.code for i in check_explanation(prose, res, acc, p)}


def test_correct_prose_passes_and_rounding_is_tolerated():
    p, res, acc = result_and_acc(**GROUP)
    assert not check_explanation("Search had the highest total revenue: 900, about 51.4% of the 1,750 total.", res, acc, p)
    assert not check_explanation(narrate(p, res, acc), res, acc, p)


def test_direction_contradictions_are_flagged():
    p, res, acc = result_and_acc(operation="time_aggregate", aggregation="sum", metric="revenue", date_column="date", time_grain="month")
    assert "wrong_direction" in {i.code for i in check_explanation("Revenue increased from 560 to 460 over the period.", res, acc, p)}
    assert not check_explanation("Revenue fell from 560 to 460 over the period.", res, acc, p)
    assert "period_not_in_result" in {i.code for i in check_explanation("Revenue peaked in 2024-07 at 730.", res, acc, p)}


def test_conclusion_exceeding_statistical_evidence_is_flagged():
    p, res, acc = result_and_acc(operation="correlation", columns=["revenue", "orders"])
    assert res.extra["significant"] is True
    res_ns = Result.model_validate({**res.model_dump(), "extra": {**res.extra, "significant": False, "p_value": 0.4}})
    kinds = {i.code for i in check_explanation("Revenue and orders have a statistically significant correlation.", res_ns, acc, p)}
    assert "overclaim" in kinds
    kinds = {i.code for i in check_explanation("Higher orders cause higher revenue (r = 0.98).", res, acc, p)}
    assert "causal_claim" in kinds
    assert "wrong_direction" in {i.code for i in check_explanation("They show a negative correlation.", res, acc, p)}


def test_misleading_candidate_is_rejected_and_deterministic_text_used():
    p, res, acc = result_and_acc(**GROUP)
    text, source, rejected = select_explanation([("llm", "Email had the highest total revenue: 500.")], p, res, acc)
    assert source == "deterministic" and text.startswith("Search had the highest")
    assert rejected and rejected[0]["source"] == "llm"
    text, source, rejected = select_explanation([("llm", "Search had the highest total revenue: 900.")], p, res, acc)
    assert source == "llm" and not rejected


def test_pipeline_fails_closed_when_even_the_deterministic_narration_is_wrong(monkeypatch):
    from app.engine import explain

    monkeypatch.setattr(explain, "narrate", lambda *a, **k: "Social had the highest total revenue: 12345.")
    rec = run(data.sales(), **GROUP)
    assert rec["status"] == "verification_failed" and rec["result"] is None and rec["explanation"]["verified"] is False
    assert "explanation_consistent_with_result" in failed(rec)


def test_statuses_distinguish_verified_limited_statistical_and_insufficient():
    assert run(data.sales(), **GROUP)["status"] == "verified"
    df = data.sales()
    df.loc[0, "revenue"] = None
    assert run(df, operation="aggregate", aggregation="sum", metric="revenue")["status"] == "verified_with_limitations"
    assert run(data.sales(), operation="correlation", columns=["revenue", "orders"])["status"] == "statistical_evidence"
    assert run(data.sales(), operation="aggregate", aggregation="sum", metric="revenue", filters=[{"column": "revenue", "op": "lt", "value": 0}])["status"] == "insufficient_evidence"
    assert run(data.sales(), operation="aggregate", aggregation="sum", metric="zzz")["status"] == "unsupported"


def test_record_is_json_serialisable_and_complete():
    import json

    rec = run(data.sales(), **GROUP)
    json.dumps(rec)
    for key in ("dataset", "plan", "columns_used", "steps", "accounting", "method", "result", "validation", "explanation", "engine_version", "executed_at", "question", "interpreter"):
        assert key in rec, key
    assert rec["dataset"]["fingerprint"] == DS["fingerprint"]
    assert copy.deepcopy(rec) == rec


# ---------------------------------------------------------------- coverage of the verifier itself
ALL_PLANS = [
    GROUP, dict(operation="group_aggregate", aggregation="mean", metric="revenue", group_by="channel", sort="asc", limit=2),
    dict(operation="aggregate", aggregation="median", metric="revenue"),
    dict(operation="time_aggregate", aggregation="sum", metric="revenue", date_column="date", time_grain="month"),
    dict(operation="correlation", columns=["revenue", "orders"]), dict(operation="distribution", metric="revenue"),
    dict(operation="distribution", metric="channel"), dict(operation="missing_values"), dict(operation="duplicates"),
]


def _numeric_paths(obj, path=()):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v not in (0, None):
                yield path + (k,)
            else:
                yield from _numeric_paths(v, path + (k,))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v != 0:
                yield path + (i,)
            else:
                yield from _numeric_paths(v, path + (i,))


@pytest.mark.parametrize("plan", ALL_PLANS, ids=lambda p: f"{p['operation']}-{p.get('aggregation', '')}")
def test_every_numeric_field_in_every_result_is_covered_by_a_check(plan):
    """Corrupt each numeric leaf of a correct result in turn: the verifier must object every single time."""
    df, p, t, comp = computed(**plan)
    base = comp.result.model_dump()
    assert not names(verify_computation(df, p, t, comp))
    escaped = []
    for path in _numeric_paths(base):
        d = copy.deepcopy(base)
        holder = d
        for k in path[:-1]:
            holder = holder[k]
        holder[path[-1]] = holder[path[-1]] * 1.013 + 0.7
        bad = comp.model_copy(deep=True)
        bad.result = Result.model_validate(d)
        if not names(verify_computation(df, p, t, bad)):
            escaped.append(path)
    assert not escaped, f"corrupted fields the verifier did not notice: {escaped}"


def test_swapped_labels_are_caught():
    df, p, t, comp = computed(**GROUP)
    rows = comp.result.table.rows
    rows[0][0], rows[1][0] = rows[1][0], rows[0][0]
    comp.result.chart.labels[0], comp.result.chart.labels[1] = comp.result.chart.labels[1], comp.result.chart.labels[0]
    assert "group_values_recomputed" in names(verify_computation(df, p, t, comp))
