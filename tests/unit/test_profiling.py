import numpy as np
import pandas as pd

from app.schemas.profile import ColumnType
from app.services.profiling import infer_column_type, profile_dataframe


def _df():
    return pd.DataFrame(
        {
            "n": [1.0, 2.0, 3.0, 4.0, 5.0, 100.0],
            "c": ["a", "b", "a", "a", None, "b"],
            "b": [True, False, True, True, False, True],
            "d": pd.to_datetime(["2024-01-01"] * 3 + ["2024-01-11"] * 3),
            "yn": ["yes", "no", "yes", "no", "yes", "yes"],
            "ds": ["2024-01-01", "2024-02-01", "2024-03-01", "2024-04-01", "2024-05-01", "2024-06-01"],
        }
    )


def test_type_detection():
    df = _df()
    assert infer_column_type(df["n"]) is ColumnType.NUMERIC
    assert infer_column_type(df["c"]) is ColumnType.CATEGORICAL
    assert infer_column_type(df["b"]) is ColumnType.BOOLEAN
    assert infer_column_type(df["d"]) is ColumnType.DATETIME
    assert infer_column_type(df["yn"]) is ColumnType.BOOLEAN
    assert infer_column_type(df["ds"]) is ColumnType.DATETIME


def test_free_text_not_datetime():
    assert infer_column_type(pd.Series(["hello world", "foo bar", "baz"])) is ColumnType.CATEGORICAL


def test_missing_and_duplicates():
    df = pd.DataFrame({"a": [1, 1, None], "b": ["x", "x", "y"]})
    p = profile_dataframe(df)
    assert p.row_count == 3 and p.column_count == 2
    assert p.missing_cell_count == 1
    assert p.duplicate_row_count == 1
    col_a = next(c for c in p.columns if c.name == "a")
    assert col_a.missing_count == 1 and col_a.missing_pct == 33.33


def test_numeric_stats_and_iqr_outliers():
    p = profile_dataframe(_df())
    stats = next(c for c in p.columns if c.name == "n").numeric
    assert stats.count == 6
    assert stats.median == 3.5
    assert stats.q1 == 2.25 and stats.q3 == 4.75
    assert stats.iqr_upper_bound == 8.5
    assert stats.outlier_count == 1  # 100.0
    assert stats.outlier_pct == 16.67


def test_boolean_and_categorical_stats():
    p = profile_dataframe(_df())
    by_name = {c.name: c for c in p.columns}
    assert by_name["b"].boolean.true_count == 4 and by_name["b"].boolean.false_count == 2
    assert by_name["yn"].boolean.true_count == 4
    top = by_name["c"].categorical.top_values
    assert (top[0].value, top[0].count) == ("a", 3)
    assert by_name["d"].datetime.span_days == 10.0


def test_clean_dataset_scores_100():
    df = pd.DataFrame({"a": [1, 2, 3, 4, 5], "b": ["u", "v", "w", "x", "y"]})
    p = profile_dataframe(df)
    assert p.quality_score == 100.0


def test_score_penalises_problems_and_is_deterministic():
    clean = profile_dataframe(pd.DataFrame({"a": [1, 2, 3, 4], "b": list("wxyz")}))
    dirty_df = pd.DataFrame({"a": [1, 1, np.nan, 500], "b": ["x", "x", None, "x"], "k": [1, 1, 1, 1]})
    dirty = profile_dataframe(dirty_df)
    assert dirty.quality_score < clean.quality_score
    assert 0 <= dirty.quality_score <= 100
    assert dirty.model_dump() == profile_dataframe(dirty_df).model_dump()


def test_constant_and_all_null_columns():
    df = pd.DataFrame({"const": [1, 1, 1], "nulls": [None, None, None]})
    p = profile_dataframe(df)
    assert all(c.is_constant for c in p.columns)
    assert p.columns[1].missing_pct == 100.0


def test_infinite_values_do_not_break_stats():
    p = profile_dataframe(pd.DataFrame({"a": [1.0, 2.0, np.inf, 3.0]}))
    assert p.columns[0].numeric.max == 3.0
