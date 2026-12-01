"""Readiness is separate from the quality score and depends on the intended analysis."""

import numpy as np
import pandas as pd

from app.readiness.evaluate import evaluate
from app.readiness.profile import build_columns, dataset_issues
from app.schemas.readiness import ReadinessState as S
from app.schemas.readiness import TaskSpec
from tests.readiness.helpers import ws_from_csv


def verdict(ws, task=None):
    cols = build_columns(ws, [], {})
    return evaluate(ws, cols, dataset_issues(ws, cols), task)


def codes(v, level=None):
    return {c.code for c in v.checks if level is None or c.level == level}


def make(tmp_path, df: pd.DataFrame):
    return ws_from_csv(tmp_path, df.to_csv(index=False))


def test_clean_dataset_passes_and_missing_values_or_outliers_alone_do_not_block(tmp_path):
    rng = np.random.default_rng(0)
    df = pd.DataFrame({"x": rng.normal(0, 1, 60).round(3), "y": rng.normal(5, 1, 60).round(3)})
    df.loc[3, "x"] = None
    df.loc[5, "y"] = 900  # outlier
    v = verdict(make(tmp_path, df), TaskSpec(type="regression", target="y", predictors=["x"]))
    assert v.status in (S.PASSED, S.NEEDS_REVIEW) and not codes(v, "blocking")


def test_general_status_needs_review_when_conversions_are_open_and_is_never_blocked(tmp_path):
    ws = ws_from_csv(tmp_path, "a,b\n1,2020-01-01\n2,2020-01-02\n3,2020-01-03\n")
    v = verdict(ws)
    assert v.status is S.NEEDS_REVIEW and "type_mismatch" in codes(v) and v.task is None and "depend on the analysis" in v.headline


def test_regression_blocks_on_text_target_and_explains_the_fix(tmp_path):
    ws = ws_from_csv(tmp_path, "sales,ad\n\"₹1,200\",5\n\"₹1,500\",6\n\"₹900\",7\n\"₹2,000\",8\n")
    v = verdict(ws, TaskSpec(type="regression", target="sales", predictors=["ad"]))
    assert v.status is S.BLOCKED and "needs_numeric_conversion" in codes(v, "blocking")
    msg = next(c for c in v.checks if c.code == "needs_numeric_conversion")
    assert "stored as text" in msg.message and msg.action and "Convert" in msg.action


def test_regression_missing_target_constant_predictor_identifier_and_leakage(tmp_path):
    rng = np.random.default_rng(1)
    base = rng.normal(0, 1, 40)
    df = pd.DataFrame({"y": base, "const": 1.0, "Customer_ID": range(1, 41), "copy": base * 2 + 1, "x": rng.normal(0, 1, 40)})
    ws = make(tmp_path, df)
    v = verdict(ws, TaskSpec(type="regression", target="nope", predictors=["x"]))
    assert "column_missing" in codes(v, "blocking")
    v = verdict(ws, TaskSpec(type="regression", target="y", predictors=["const", "Customer_ID", "copy", "x"]))
    assert {"constant_predictor", "identifier_as_feature", "possible_leakage"} <= codes(v, "review") and v.status is S.NEEDS_REVIEW
    assert "target_as_predictor" in codes(verdict(ws, TaskSpec(type="regression", target="y", predictors=["y"])), "blocking")


def test_regression_insufficient_and_small_samples(tmp_path):
    ws = make(tmp_path, pd.DataFrame({"y": [1.0, 2.0, 3.0], "a": [1.0, 2.0, 3.5], "b": [2.0, 1.0, 0.0], "c": [5.0, 3.0, 9.0]}))
    assert "insufficient_rows" in codes(verdict(ws, TaskSpec(type="regression", target="y", predictors=["a", "b", "c"])), "blocking")
    ws = make(tmp_path, pd.DataFrame({"y": np.arange(15.0), "a": np.arange(15.0) ** 1.5}))
    assert "few_observations" in codes(verdict(ws, TaskSpec(type="regression", target="y", predictors=["a"])), "review")


def test_regression_reports_rows_lost_to_missing_values(tmp_path):
    df = pd.DataFrame({"y": np.arange(50.0), "a": np.arange(50.0) % 7})
    df.loc[:19, "a"] = None
    v = verdict(make(tmp_path, df), TaskSpec(type="regression", target="y", predictors=["a"]))
    assert "missing_rows_dropped" in codes(v, "review") and not codes(v, "blocking")


def test_correlation_checks(tmp_path):
    ws = make(tmp_path, pd.DataFrame({"a": [1.0, 2.0, 3.0, 4.0], "t": list("abcd")}))
    assert "not_numeric" in codes(verdict(ws, TaskSpec(type="correlation", target="a", predictors=["t"])), "blocking")
    assert "same_column" in codes(verdict(ws, TaskSpec(type="correlation", target="a", predictors=["a"])), "blocking")
    assert "needs_two_columns" in codes(verdict(ws, TaskSpec(type="correlation", target="a")), "blocking")


def test_classification_checks(tmp_path):
    ws = make(tmp_path, pd.DataFrame({"label": ["a"] * 95 + ["b"] * 5, "x": np.arange(100.0)}))
    v = verdict(ws, TaskSpec(type="classification", target="label", predictors=["x"]))
    assert "class_imbalance" in codes(v, "review") and not codes(v, "blocking")
    assert "single_class" in codes(verdict(make(tmp_path, pd.DataFrame({"label": ["a"] * 10, "x": range(10)})), TaskSpec(type="classification", target="label", predictors=["x"])), "blocking")
    assert "tiny_class" in codes(verdict(make(tmp_path, pd.DataFrame({"label": ["a"] * 9 + ["b"], "x": range(10)})), TaskSpec(type="classification", target="label", predictors=["x"])), "blocking")


def test_time_series_checks(tmp_path):
    text_dates = ws_from_csv(tmp_path, "t,v\n2026-01-01,1\n2026-01-02,2\n2026-01-03,3\n")
    v = verdict(text_dates, TaskSpec(type="time_series", time_column="t", target="v"))
    assert "time_not_parsed" in codes(v, "blocking")
    from app.readiness import transforms as T
    from app.schemas.readiness import ConvertDatetime

    ws, _ = T.apply(text_dates, ConvertDatetime(column="t", format="%Y-%m-%d"))
    dup = ws_from_csv(tmp_path, "t,v\n2026-01-01,1\n2026-01-01,2\n2026-01-03,3\n2026-02-20,4\n", "dup.csv")
    dup, _ = T.apply(dup, ConvertDatetime(column="t", format="%Y-%m-%d"))
    v2 = verdict(dup, TaskSpec(type="time_series", time_column="t", target="v"))
    assert {"duplicate_timestamps"} <= codes(v2, "review") and "leakage_note" in codes(v2, "info") and "irregular_intervals" in codes(v2)
    assert not codes(verdict(ws, TaskSpec(type="time_series", time_column="t", target="v")), "blocking")


def test_eda_checks_and_empty_dataset_blocking(tmp_path):
    ws = make(tmp_path, pd.DataFrame({"a": [1, 2, 3], "b": [None, None, None]}))
    assert "column_empty" in codes(verdict(ws, TaskSpec(type="eda", predictors=["b"])), "blocking")
    assert "column_missing" in codes(verdict(ws, TaskSpec(type="eda", predictors=["zzz"])), "blocking")
    ws.typed = ws.typed.iloc[0:0]
    ws.raw = ws.raw.iloc[0:0]
    assert verdict(ws).status is S.BLOCKED
