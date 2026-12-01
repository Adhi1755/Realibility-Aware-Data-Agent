"""Engine answers vs hand-calculated ground truth on a synthetic dataset."""

import math

import numpy as np
import pytest
from scipy import stats

from app.engine.pipeline import run_pipeline
from app.engine.plan import QueryPlan
from tests.engine import data

DS = {"id": "t", "filename": "synthetic.csv", "fingerprint": "f" * 64}


def run(df, **plan):
    return run_pipeline(df, QueryPlan(**plan), dataset=DS, question="test", interpreter={"source": "test"})


def failed(rec):
    return [c["name"] for c in rec["validation"]["checks"] if not c["passed"]]


def test_group_sum_ranks_channels_and_matches_hand_totals():
    rec = run(data.sales(), operation="group_aggregate", aggregation="sum", metric="revenue", group_by="channel", include_share=True)
    assert rec["status"] == "verified" and not failed(rec)
    got = {r[0]: r[1] for r in rec["result"]["table"]["rows"]}
    assert got == data.BY_CHANNEL
    assert [r[0] for r in rec["result"]["table"]["rows"]] == ["Search", "Email", "Social"]
    assert rec["result"]["extra"]["highest"] == {"group": "Search", "value": 900}
    shares = {r[0]: r[3] for r in rec["result"]["table"]["rows"]}
    assert shares["Search"] == pytest.approx(900 / 1750 * 100)
    assert sum(shares.values()) == pytest.approx(100.0)
    assert rec["explanation"]["text"].startswith("Search had the highest total revenue: 900")
    assert rec["accounting"] == {"rows_total": 12, "rows_after_filters": 12, "rows_used": 12, "excluded": {}}


def test_ascending_sort_and_limit():
    rec = run(data.sales(), operation="group_aggregate", aggregation="sum", metric="revenue", group_by="channel", sort="asc", limit=2)
    assert [r[0] for r in rec["result"]["table"]["rows"]] == ["Social", "Email"]
    assert rec["result"]["table"]["truncated"] is True
    assert rec["status"] == "verified"
    assert "Social had the lowest" in rec["explanation"]["text"]


@pytest.mark.parametrize("agg,expected", [("sum", 1750), ("mean", data.MEAN), ("median", data.MEDIAN), ("min", 50), ("max", 300), ("count", 12)])
def test_scalar_aggregations(agg, expected):
    rec = run(data.sales(), operation="aggregate", aggregation=agg, metric="revenue")
    assert rec["status"] == "verified"
    assert rec["result"]["headline"]["value"] == pytest.approx(expected)
    assert any(c["name"] == "value_recomputed" and c["independent"] for c in rec["validation"]["checks"])


def test_nunique_and_row_count():
    assert run(data.sales(), operation="aggregate", aggregation="nunique", metric="channel")["result"]["headline"]["value"] == 3
    assert run(data.sales(), operation="aggregate", aggregation="count")["result"]["headline"]["value"] == 12


def test_filter_excludes_cancelled_and_counts_rows():
    rec = run(data.sales(), operation="aggregate", aggregation="sum", metric="revenue",
              filters=[{"column": "cancelled", "op": "eq", "value": False}])
    assert rec["result"]["headline"]["value"] == data.TOTAL_NOT_CANCELLED
    assert rec["accounting"]["rows_after_filters"] == 10 and rec["accounting"]["excluded"] == {"filtered_out": 2}
    rec = run(data.sales(), operation="group_aggregate", aggregation="sum", metric="revenue", group_by="channel",
              filters=[{"column": "cancelled", "op": "ne", "value": True}])
    assert dict((r[0], r[1]) for r in rec["result"]["table"]["rows"])["Search"] == data.SEARCH_NOT_CANCELLED


def test_text_filter_is_case_insensitive_and_numeric_filter_works():
    rec = run(data.sales(), operation="aggregate", aggregation="sum", metric="revenue", filters=[{"column": "channel", "op": "eq", "value": "  email "}])
    assert rec["result"]["headline"]["value"] == 500
    rec = run(data.sales(), operation="aggregate", aggregation="count", filters=[{"column": "revenue", "op": "gte", "value": 200}])
    assert rec["result"]["headline"]["value"] == 4  # 250, 300, 200, 200


def test_time_aggregation_by_month_and_trend():
    rec = run(data.sales(), operation="time_aggregate", aggregation="sum", metric="revenue", date_column="date", time_grain="month")
    assert rec["status"] == "verified" and not failed(rec)
    assert {r[0]: r[1] for r in rec["result"]["table"]["rows"]} == data.MONTHLY
    ex = rec["result"]["extra"]
    assert ex["change"] == -100 and ex["change_pct"] == pytest.approx(-100 / 560 * 100)
    assert ex["peak"] == {"period": "2024-02", "value": 730}
    assert "fell from 560 to 460" in rec["explanation"]["text"]


def test_correlation_matches_numpy_and_scipy():
    df = data.sales()
    rec = run(df, operation="correlation", columns=["revenue", "orders"])
    r_np = np.corrcoef(df.revenue, df.orders)[0, 1]
    _, p = stats.pearsonr(df.revenue, df.orders)
    ex = rec["result"]["extra"]
    assert rec["status"] == "statistical_evidence" and not failed(rec)
    assert ex["r"] == pytest.approx(r_np) and ex["p_value"] == pytest.approx(p) and ex["n"] == 12
    assert "does not show that one causes the other" in rec["explanation"]["text"]
    rec = run(df, operation="correlation", columns=["revenue", "orders"], correlation_method="spearman")
    assert rec["result"]["extra"]["r"] == pytest.approx(stats.spearmanr(df.revenue, df.orders)[0]) and not failed(rec)


def test_distribution_numeric_and_categorical():
    rec = run(data.sales(), operation="distribution", metric="revenue")
    s = rec["result"]["extra"]["stats"]
    assert (s["count"], s["median"], s["min"], s["max"]) == (12, data.MEDIAN, 50, 300) and s["mean"] == pytest.approx(data.MEAN)
    assert sum(r[1] for r in rec["result"]["table"]["rows"]) == 12 and not failed(rec)
    rec = run(data.sales(), operation="distribution", metric="channel")
    assert rec["result"]["extra"]["top"]["count"] == 4 and not failed(rec)


def test_dataset_info_missing_and_duplicates():
    df = data.sales()
    rec = run(df, operation="dataset_info")
    assert rec["result"]["extra"] == {"row_count": 12, "column_count": 5} and not failed(rec)
    df2 = df.copy()
    df2.loc[2, "revenue"] = None
    df2.loc[3, "channel"] = "  "
    df2 = __import__("pandas").concat([df2, df2.iloc[[0, 0, 1]]], ignore_index=True)
    rec = run(df2, operation="missing_values")
    got = {r[0]: r[1] for r in rec["result"]["table"]["rows"]}
    assert got["revenue"] == 1 and got["channel"] == 1 and got["date"] == 0 and not failed(rec)
    rec = run(df2, operation="duplicates")
    assert rec["result"]["extra"]["duplicate_rows"] == 3 and rec["result"]["extra"]["groups"] == 2 and not failed(rec)
    rec = run(df2, operation="duplicates", columns=["channel"])
    assert not failed(rec) and rec["result"]["extra"]["duplicate_rows"] == len(df2) - df2["channel"].nunique(dropna=False)


def test_large_dataset_is_correct_and_fast():
    import time

    df = data.large()
    t0 = time.perf_counter()
    rec = run(df, operation="group_aggregate", aggregation="mean", metric="revenue", group_by="channel")
    elapsed = time.perf_counter() - t0
    assert rec["status"] == "verified" and not failed(rec)
    expected = df.groupby("channel").revenue.mean().max()
    assert rec["result"]["extra"]["highest"]["value"] == pytest.approx(expected)
    assert elapsed < 15, f"50k-row grouped query with independent verification took {elapsed:.1f}s"
    assert math.isfinite(elapsed)
