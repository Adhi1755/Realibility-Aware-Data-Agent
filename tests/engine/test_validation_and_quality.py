"""Invalid plans, hostile/dirty data, empty results and unsupported requests must be recorded honestly."""

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from app.engine.plan import QueryPlan
from app.engine.typing_ import infer_types
from app.engine.validator import validate_plan
from tests.engine import data
from tests.engine.test_ground_truth import failed, run

TYPES = infer_types(data.sales())


def codes(**plan):
    return {i.code for i in validate_plan(QueryPlan(**plan), TYPES)}


def test_unknown_column_gets_suggestion():
    issues = validate_plan(QueryPlan(operation="aggregate", aggregation="sum", metric="revnue"), TYPES)
    assert issues[0].code == "unknown_column" and "revenue" in issues[0].message


@pytest.mark.parametrize("plan,code", [
    (dict(operation="aggregate", aggregation="sum", metric="channel"), "incompatible_type"),
    (dict(operation="group_aggregate", aggregation="sum", metric="revenue", group_by="revenue"), "incompatible_type"),
    (dict(operation="group_aggregate", aggregation="sum", metric="revenue"), "missing_parameter"),
    (dict(operation="aggregate", aggregation="sum", metric="revenue", group_by="channel"), "unexpected_parameter"),
    (dict(operation="aggregate", aggregation="sum"), "missing_parameter"),
    (dict(operation="dataset_info", filters=[{"column": "channel", "op": "eq", "value": "x"}]), "unexpected_parameter"),
    (dict(operation="aggregate", aggregation="sum", metric="revenue", filters=[{"column": "revenue", "op": "gt", "value": "ten"}]), "invalid_filter_value"),
    (dict(operation="aggregate", aggregation="sum", metric="revenue", filters=[{"column": "channel", "op": "gt", "value": "a"}]), "incompatible_operator"),
    (dict(operation="aggregate", aggregation="sum", metric="revenue", filters=[{"column": "channel", "op": "in", "value": "a"}]), "invalid_filter_value"),
    (dict(operation="aggregate", aggregation="sum", metric="revenue", filters=[{"column": "date", "op": "gt", "value": "not a date"}]), "invalid_filter_value"),
    (dict(operation="aggregate", aggregation="sum", metric="revenue", filters=[{"column": "nope", "op": "eq", "value": 1}]), "unknown_column"),
    (dict(operation="correlation", columns=["revenue", "revenue"]), "invalid_parameter"),
    (dict(operation="correlation", columns=["revenue", "channel"]), "incompatible_type"),
    (dict(operation="time_aggregate", aggregation="sum", metric="revenue", date_column="channel", time_grain="month"), "incompatible_type"),
    (dict(operation="group_aggregate", aggregation="mean", metric="revenue", group_by="channel", include_share=True), "invalid_parameter"),
])
def test_invalid_plans_are_rejected(plan, code):
    assert code in codes(**plan)


def test_malformed_plans_never_reach_the_engine():
    for bad in [dict(operation="exec", metric="x"), dict(operation="aggregate", code="__import__('os')"), dict(operation="aggregate", limit=0),
                dict(operation="group_aggregate", limit=10_000), dict(operation="aggregate", filters=[{"column": "a", "op": "regex", "value": "x"}])]:
        with pytest.raises(ValidationError):
            QueryPlan(**bad)


def test_invalid_plan_is_recorded_as_unsupported_not_computed():
    rec = run(data.sales(), operation="aggregate", aggregation="sum", metric="nope")
    assert rec["status"] == "unsupported" and rec["result"] is None
    assert rec["validation"]["plan_issues"][0]["code"] == "unknown_column"


def test_formula_like_filter_values_are_data_not_code():
    rec = run(data.sales(), operation="aggregate", aggregation="count",
              filters=[{"column": "channel", "op": "eq", "value": "__import__('os').system('echo pwned')"}])
    assert rec["status"] == "insufficient_evidence" and rec["result"] is None  # simply matches no rows


def test_empty_result_is_insufficient_evidence_with_reason():
    rec = run(data.sales(), operation="group_aggregate", aggregation="sum", metric="revenue", group_by="channel",
              filters=[{"column": "revenue", "op": "gt", "value": 10_000}])
    assert rec["status"] == "insufficient_evidence" and rec["result"] is None
    assert "No rows remain" in rec["explanation"]["text"]
    assert rec["accounting"]["rows_total"] == 12


def test_invalid_and_missing_numbers_are_excluded_counted_and_flagged():
    df = pd.concat([data.sales()] * 6, ignore_index=True)  # 72 rows so dirty cells stay a minority of a numeric column
    df["revenue"] = df["revenue"].astype(object)
    df.loc[0, "revenue"] = "12abc"       # invalid
    df.loc[1, "revenue"] = None          # missing
    df.loc[2, "revenue"] = "n/a"         # invalid
    df.loc[3, "revenue"] = float("inf")  # non-finite counts as invalid
    rec = run(df, operation="aggregate", aggregation="sum", metric="revenue")
    assert rec["status"] == "verified_with_limitations" and not failed(rec)
    assert rec["accounting"]["excluded"] == {"missing_metric": 1, "invalid_metric": 3}
    assert rec["result"]["headline"]["value"] == data.TOTAL * 6 - 100 - 250 - 150 - 80
    assert any("could not be read as numbers" in l for l in rec["limitations"])


def test_group_with_missing_group_key_and_mixed_case_groups():
    df = data.sales()
    df.loc[0, "channel"] = None
    df.loc[1, "channel"] = "search"  # different group: grouping is case-sensitive and says so
    rec = run(df, operation="group_aggregate", aggregation="sum", metric="revenue", group_by="channel")
    assert rec["accounting"]["excluded"] == {"missing_group": 1} and not failed(rec)
    names = {r[0] for r in rec["result"]["table"]["rows"]}
    assert {"Search", "search"} <= names


def test_mixed_date_formats_and_unparseable_dates():
    good = ["2024-01-05", "05/02/2024", "March 3, 2024", "2024-03-20", "2024-01-30", "2024-02-11", "2024-02-20", "2024-03-01"] * 4
    df = pd.DataFrame({"when": good + ["garbage", None], "v": range(1, len(good) + 3)})
    assert infer_types(df)["when"].value == "datetime"
    rec = run(df, operation="time_aggregate", aggregation="sum", metric="v", date_column="when", time_grain="month")
    assert not failed(rec)
    assert rec["accounting"]["excluded"] == {"missing_date": 2}
    assert any("unreadable date" in l for l in rec["limitations"])
    assert {r[0] for r in rec["result"]["table"]["rows"]} == {"2024-01", "2024-02", "2024-03", "2024-05"}  # 05/02/2024 is read month-first
    assert any("ambiguous" in l for l in rec["limitations"])


def test_correlation_edge_cases():
    df = pd.DataFrame({"a": [1.0, 2.0], "b": [3.0, 4.0]})
    assert run(df, operation="correlation", columns=["a", "b"])["status"] == "insufficient_evidence"
    df = pd.DataFrame({"a": [1.0, 2.0, 3.0, 4.0], "b": [5.0] * 4})
    rec = run(df, operation="correlation", columns=["a", "b"])
    assert rec["status"] == "insufficient_evidence" and "constant" in rec["explanation"]["text"]
    df = pd.DataFrame({"a": [1.0, 2.0, np.nan, 4.0, 5.0], "b": [2.0, 4.1, 6.0, np.nan, 10.2]})
    rec = run(df, operation="correlation", columns=["a", "b"])
    assert rec["result"]["extra"]["n"] == 3 and rec["accounting"]["excluded"] == {"missing_pair": 2}
    assert rec["status"] == "statistical_evidence" and any("imprecise" in l for l in rec["limitations"])


def test_outliers_are_not_silently_removed():
    df = data.sales()
    df.loc[0, "revenue"] = 1_000_000
    rec = run(df, operation="aggregate", aggregation="max", metric="revenue")
    assert rec["result"]["headline"]["value"] == 1_000_000 and rec["accounting"]["excluded"] == {}


def test_numeric_looking_strings_are_numeric_but_mostly_text_is_not():
    df = pd.DataFrame({"mostly_numbers": ["1", "2", "3", "4", "5", "6", "7", "8", "9", "x"], "text": list("abcdefghij")})
    t = infer_types(df)
    assert t["mostly_numbers"].value == "numeric" and t["text"].value == "categorical"


def test_ties_are_deterministic_and_reported():
    df = pd.DataFrame({"g": ["b", "a", "c", "a", "b"], "v": [1, 1, 5, 1, 1]})
    rec = run(df, operation="group_aggregate", aggregation="sum", metric="v", group_by="g")
    assert [r[0] for r in rec["result"]["table"]["rows"]] == ["a", "b", "c"][::-1][:1] + ["a", "b"] and not failed(rec)
    df = pd.DataFrame({"g": ["b", "a"], "v": [3, 3]})
    rec = run(df, operation="group_aggregate", aggregation="sum", metric="v", group_by="g")
    assert rec["result"]["extra"]["highest"]["group"] == "a" and "tie" in rec["explanation"]["text"]


def test_correlation_with_an_identifier_column_is_flagged():
    df = pd.DataFrame({"Restaurant ID": list(range(1, 41)), "votes": [(i * 7) % 13 + i / 10 for i in range(40)]})
    rec = run(df, operation="correlation", columns=["Restaurant ID", "votes"])
    assert not failed(rec)
    assert any("looks like an identifier" in l and "Restaurant ID" in l for l in rec["limitations"])
    clean = run(data.sales(), operation="correlation", columns=["revenue", "orders"])
    assert not any("identifier" in l for l in clean["limitations"])


def test_digit_strings_with_leading_zeros_are_identifiers_not_numbers():
    df = pd.DataFrame({"Customer_ID": ["0123", "123", "00456", "789"], "v": [1, 2, 3, 4]})
    assert infer_types(df)["Customer_ID"].value == "categorical"
    rec = run(df, operation="aggregate", aggregation="nunique", metric="Customer_ID")
    assert rec["result"]["headline"]["value"] == 4 and not failed(rec)  # "0123" and "123" stay distinct
