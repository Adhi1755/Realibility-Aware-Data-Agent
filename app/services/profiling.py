"""Deterministic dataset profiling. Pure pandas/numpy, no I/O."""

import re
import warnings

import numpy as np
import pandas as pd

from app.schemas.profile import (
    BooleanStats,
    CategoricalStats,
    ColumnProfile,
    ColumnType,
    DatetimeStats,
    NumericStats,
    ProfileResult,
    QualityBreakdown,
    TopValue,
)

IQR_MULTIPLIER = 1.5
TOP_VALUES = 5
DATETIME_SAMPLE_SIZE = 1000
DATETIME_MIN_PARSE_RATIO = 0.95

BOOLEAN_TOKENS = {"true", "false", "yes", "no", "t", "f", "y", "n"}
TRUE_TOKENS = {"true", "yes", "t", "y"}
_DATE_LIKE = re.compile(r"^(?=.*\d)(?=.*[-/:.\s]).{6,}$")

# Weights of the data-quality score; they sum to 1.
QUALITY_WEIGHTS = {"completeness": 0.5, "uniqueness": 0.2, "outlier_free": 0.2, "column_validity": 0.1}


def _round(value: float | None, digits: int = 4) -> float | None:
    if value is None or not np.isfinite(value):
        return None
    return round(float(value), digits)


def _pct(part: int, whole: int) -> float:
    return round(100.0 * part / whole, 2) if whole else 0.0


def _is_bool_like(series: pd.Series) -> bool:
    if pd.api.types.is_bool_dtype(series):
        return True
    values = series.dropna()
    if values.empty or pd.api.types.is_numeric_dtype(values):
        return False
    if all(isinstance(v, (bool, np.bool_)) for v in values):
        return True
    if not all(isinstance(v, str) for v in values):
        return False
    return set(values.str.strip().str.lower().unique()) <= BOOLEAN_TOKENS


def _parse_datetimes(series: pd.Series) -> pd.Series:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return pd.to_datetime(series, errors="coerce", format="mixed")


def _is_datetime_like(series: pd.Series) -> bool:
    if pd.api.types.is_datetime64_any_dtype(series):
        return True
    values = series.dropna()
    if values.empty or not all(isinstance(v, str) for v in values):
        return False
    sample = values.head(DATETIME_SAMPLE_SIZE)
    if sample.map(lambda v: bool(_DATE_LIKE.match(v.strip()))).mean() < DATETIME_MIN_PARSE_RATIO:
        return False  # a few junk cells must not turn a date column into text; they are counted as invalid later
    return _parse_datetimes(sample).notna().mean() >= DATETIME_MIN_PARSE_RATIO


def infer_column_type(series: pd.Series) -> ColumnType:
    if _is_bool_like(series):
        return ColumnType.BOOLEAN
    if pd.api.types.is_numeric_dtype(series):
        return ColumnType.NUMERIC
    if _is_datetime_like(series):
        return ColumnType.DATETIME
    return ColumnType.CATEGORICAL


def _numeric_stats(series: pd.Series) -> NumericStats:
    values = pd.to_numeric(series, errors="coerce").replace([np.inf, -np.inf], np.nan).dropna()
    if values.empty:
        return NumericStats(
            count=0, mean=None, std=None, min=None, q1=None, median=None, q3=None, max=None,
            iqr_lower_bound=None, iqr_upper_bound=None, outlier_count=0, outlier_pct=0.0,
        )  # fmt: skip
    q1, median, q3 = (float(values.quantile(q)) for q in (0.25, 0.5, 0.75))
    iqr = q3 - q1
    lower, upper = q1 - IQR_MULTIPLIER * iqr, q3 + IQR_MULTIPLIER * iqr
    outliers = int(((values < lower) | (values > upper)).sum())
    return NumericStats(
        count=int(values.size),
        mean=_round(values.mean()),
        std=_round(values.std(ddof=1)) if values.size > 1 else None,
        min=_round(values.min()),
        q1=_round(q1),
        median=_round(median),
        q3=_round(q3),
        max=_round(values.max()),
        iqr_lower_bound=_round(lower),
        iqr_upper_bound=_round(upper),
        outlier_count=outliers,
        outlier_pct=_pct(outliers, int(values.size)),
    )


def _categorical_stats(series: pd.Series) -> CategoricalStats:
    counts = series.dropna().astype(str).value_counts()
    # Sort by count desc then value asc so ties are deterministic.
    ordered = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:TOP_VALUES]
    return CategoricalStats(top_values=[TopValue(value=v, count=int(c)) for v, c in ordered])


def _datetime_stats(series: pd.Series) -> DatetimeStats:
    values = series if pd.api.types.is_datetime64_any_dtype(series) else _parse_datetimes(series)
    values = values.dropna()
    if values.empty:
        return DatetimeStats(min=None, max=None, span_days=None)
    low, high = values.min(), values.max()
    return DatetimeStats(
        min=low.isoformat(), max=high.isoformat(), span_days=_round((high - low).total_seconds() / 86400, 2)
    )


def _boolean_stats(series: pd.Series) -> BooleanStats:
    values = series.dropna()
    if pd.api.types.is_bool_dtype(values) or values.map(lambda v: isinstance(v, (bool, np.bool_))).all():
        truthy = values.astype(bool)
    else:
        truthy = values.astype(str).str.strip().str.lower().isin(TRUE_TOKENS)
    true_count = int(truthy.sum())
    return BooleanStats(true_count=true_count, false_count=int(values.size) - true_count)


def profile_column(series: pd.Series, position: int) -> ColumnProfile:
    total = int(series.size)
    missing = int(series.isna().sum())
    unique = int(series.nunique(dropna=True))
    col_type = infer_column_type(series)
    profile = ColumnProfile(
        name=str(series.name),
        position=position,
        inferred_type=col_type,
        pandas_dtype=str(series.dtype),
        non_null_count=total - missing,
        missing_count=missing,
        missing_pct=_pct(missing, total),
        unique_count=unique,
        is_constant=unique <= 1,
    )
    if col_type is ColumnType.NUMERIC:
        profile.numeric = _numeric_stats(series)
    elif col_type is ColumnType.DATETIME:
        profile.datetime = _datetime_stats(series)
    elif col_type is ColumnType.BOOLEAN:
        profile.boolean = _boolean_stats(series)
    else:
        profile.categorical = _categorical_stats(series)
    return profile


def _quality(
    rows: int, cols: int, missing_cells: int, duplicates: int, columns: list[ColumnProfile]
) -> tuple[float, QualityBreakdown]:
    cells = rows * cols
    completeness = 1 - missing_cells / cells if cells else 0.0
    uniqueness = 1 - duplicates / rows if rows else 0.0

    numeric = [c.numeric for c in columns if c.numeric]
    numeric_values = sum(n.count for n in numeric)
    outliers = sum(n.outlier_count for n in numeric)
    outlier_free = 1 - outliers / numeric_values if numeric_values else 1.0

    constant_columns = sum(1 for c in columns if c.is_constant)
    column_validity = 1 - constant_columns / cols if cols else 0.0

    parts = {
        "completeness": completeness,
        "uniqueness": uniqueness,
        "outlier_free": outlier_free,
        "column_validity": column_validity,
    }
    score = 100 * sum(QUALITY_WEIGHTS[k] * v for k, v in parts.items())
    breakdown = QualityBreakdown(
        **{k: round(v, 4) for k, v in parts.items()}, weights=dict(QUALITY_WEIGHTS)
    )
    return round(score, 2), breakdown


def profile_dataframe(df: pd.DataFrame) -> ProfileResult:
    rows, cols = df.shape
    columns = [profile_column(df.iloc[:, i].rename(str(df.columns[i])), i) for i in range(cols)]
    missing_cells = int(df.isna().sum().sum())
    duplicates = int(df.duplicated().sum())
    score, breakdown = _quality(rows, cols, missing_cells, duplicates, columns)
    return ProfileResult(
        row_count=rows,
        column_count=cols,
        duplicate_row_count=duplicates,
        duplicate_row_pct=_pct(duplicates, rows),
        missing_cell_count=missing_cells,
        missing_cell_pct=_pct(missing_cells, rows * cols),
        quality_score=score,
        quality_breakdown=breakdown,
        columns=columns,
    )
