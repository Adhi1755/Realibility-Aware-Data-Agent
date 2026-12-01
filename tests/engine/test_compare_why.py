"""The “why” comparison, minimum group size, location questions and typo-tolerant column matching."""

import copy

import numpy as np
import pandas as pd
import pytest

from app.engine.executor import execute_plan, holm_adjust
from app.engine.intent import build_schema_view, interpret_rules
from app.engine.plan import InterpretationStatus as S
from app.engine.plan import QueryPlan
from app.engine.record import Result
from app.engine.typing_ import infer_types
from app.engine.validator import validate_plan
from app.engine.verifier import verify_computation
from tests.engine.test_ground_truth import failed, run


def planted(seed=1, n=800) -> pd.DataFrame:
    """SYNTHETIC: city A is truly different on Votes (+40) and Cost (+150); nothing else differs."""
    r = np.random.default_rng(seed)
    city = r.choice(["A", "B", "C", "D"], n)
    cost = r.normal(500, 80, n) + np.where(city == "A", 150, 0)
    return pd.DataFrame({
        "City": city, "Votes": r.poisson(30, n) + np.where(city == "A", 40, 0), "Cost": cost.round(0),
        "Noise": r.normal(0, 1, n).round(3), "Delivery": r.choice(["Yes", "No"], n, p=[0.3, 0.7]),
        "Price range": np.clip(np.round(1 + (cost - 300) / 200 + r.normal(0, 0.4, n)), 1, 4), "Restaurant ID": range(n),
    })


COMPARE = dict(operation="compare_group", group_by="City", group_value="A", metric="Price range")


def test_compare_finds_planted_differences_and_nothing_else():
    rec = run(planted(), **COMPARE)
    assert rec["status"] == "verified" and not failed(rec)
    ex = rec["result"]["extra"]
    assert {f["factor"] for f in ex["findings"]} == {"Votes", "Cost"} and all(f["direction"] == "higher" for f in ex["findings"])
    rows = {r[0]: r for r in rec["result"]["table"]["rows"]}
    assert rows["Votes"][2] == pytest.approx(40, abs=4) and rows["Cost"][2] == pytest.approx(150, abs=15)
    assert "Noise" in rows and rows["Noise"][5] > 0.05          # a null factor is not called notable
    assert not any("Restaurant ID" in r[0] for r in rec["result"]["table"]["rows"])  # identifiers are not compared
    assert "Price range" not in rows                              # the ranked metric is not its own explanation
    assert "not proof" in rec["explanation"]["text"] and rec["explanation"]["text"].startswith("In A, Votes is higher")
    assert any("do not establish" in l for l in rec["limitations"])


def test_multiple_comparisons_are_corrected_and_null_data_yields_no_reason():
    r = np.random.default_rng(3)
    df = pd.DataFrame({"g": r.choice(list("ab"), 400), **{f"x{i}": r.normal(0, 1, 400) for i in range(25)}, "m": r.normal(0, 1, 400)})
    rec = run(df, operation="compare_group", group_by="g", group_value="a", metric="m")
    assert rec["status"] == "verified" and rec["result"]["extra"]["tested"] == 25 and rec["result"]["extra"]["notable"] == 0
    assert "does not point to a clear reason" in rec["explanation"]["text"]
    raw = [0.01, 0.02, 0.03, 0.5]
    assert holm_adjust(raw) == pytest.approx([0.04, 0.06, 0.06, 0.5])  # hand-calculated Holm


def test_compare_needs_enough_rows_on_both_sides_and_is_recorded_honestly():
    df = planted(n=300)
    df.loc[df.index[:3], "City"] = "Tiny"
    rec = run(df, operation="compare_group", group_by="City", group_value="Tiny", metric="Price range")
    assert rec["status"] == "insufficient_evidence" and "at least 5" in rec["explanation"]["text"] and rec["result"] is None


def test_compare_plan_validation():
    t = infer_types(planted(n=100))
    codes = lambda **p: {i.code for i in validate_plan(QueryPlan(**p), t)}  # noqa: E731
    assert "missing_parameter" in codes(operation="compare_group", group_by="City", metric="Price range")
    assert "incompatible_type" in codes(operation="compare_group", group_by="Votes", group_value="1", metric="Price range")
    assert "incompatible_type" in codes(operation="compare_group", group_by="City", group_value="A", metric="City")
    assert "unexpected_parameter" in codes(operation="aggregate", aggregation="sum", metric="Votes", group_value="A")


def test_min_group_size_removes_tiny_groups_and_reconciles_rows():
    df = pd.DataFrame({"g": ["a"] * 10 + ["b"] * 10 + ["tiny"], "v": [1] * 10 + [2] * 10 + [100]})
    rec = run(df, operation="group_aggregate", aggregation="mean", metric="v", group_by="g", min_group_size=5)
    assert rec["status"] == "verified" and not failed(rec)
    assert rec["result"]["extra"]["highest"]["group"] == "b"  # the one-row group with 100 cannot win
    assert rec["accounting"]["excluded"] == {"small_group": 1} and rec["accounting"]["rows_used"] == 20
    assert any("fewer than 5 rows" in l for l in rec["limitations"])
    without = run(df, operation="group_aggregate", aggregation="mean", metric="v", group_by="g")
    assert without["result"]["extra"]["highest"]["group"] == "tiny"
    all_small = run(df, operation="group_aggregate", aggregation="mean", metric="v", group_by="g", min_group_size=50)
    assert all_small["status"] == "insufficient_evidence"


def _paths(obj, path=()):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v not in (0, None):
                yield path + (k,)
            else:
                yield from _paths(v, path + (k,))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v != 0:
                yield path + (i,)
            else:
                yield from _paths(v, path + (i,))


def test_every_numeric_field_of_a_comparison_is_covered_by_a_check():
    df = planted(n=400)
    types = infer_types(df)
    plan = QueryPlan(**COMPARE)
    comp = execute_plan(df, plan, types)
    assert not [c for c in verify_computation(df, plan, types, comp) if not c.passed]
    base = comp.result.model_dump()
    escaped = []
    for path in _paths(base):
        d = copy.deepcopy(base)
        h = d
        for k in path[:-1]:
            h = h[k]
        h[path[-1]] = h[path[-1]] * 1.013 + 0.7
        bad = comp.model_copy(deep=True)
        bad.result = Result.model_validate(d)
        if not [c for c in verify_computation(df, plan, types, bad) if not c.passed]:
            escaped.append(path)
    assert not escaped, escaped


# ---------------------------------------------------------------- interpretation of the user's own question
def zomato_like() -> pd.DataFrame:
    r = np.random.default_rng(2)
    n = 400
    return pd.DataFrame({"Restaurant ID": range(n), "Country Code": r.choice([1, 91, 216], n), "City": r.choice([f"city{i}" for i in range(40)], n),
                         "Locality": r.choice([f"loc{i}" for i in range(300)], n), "Price range": r.integers(1, 5, n), "Votes": r.integers(0, 900, n)})


def test_where_and_why_question_becomes_ranked_means_with_a_comparison_of_the_winner():
    df = zomato_like()
    sv = build_schema_view(df, infer_types(df))
    i = interpret_rules("Where the price rage is maximum and why?", sv)  # note the typo: "rage"
    p = i.plan
    assert i.status is S.OK and i.explain is True
    assert (p.operation.value, p.group_by, p.metric, p.aggregation.value, p.min_group_size, p.limit) == ("group_aggregate", "City", "Price range", "mean", 5, 10)
    assert "average" in i.message and "“where” to mean City" in i.message
    assert interpret_rules("Does price range significantly affect votes?", sv).status is S.INFERENTIAL
    assert interpret_rules("why did votes drop", sv).status is S.INFERENTIAL
    assert interpret_rules("which city has the highest votes", sv).explain is False
