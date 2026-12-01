"""Column type resolution for the engine (shared by validation and execution)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from app.schemas.profile import ColumnType
from app.services.profiling import infer_column_type

NUMERIC_LIKE_MIN_RATIO = 0.9  # an object column is treated as numeric (with invalid cells) if >=90% of values parse


def numeric_series(series: pd.Series) -> pd.Series:
    """Coerce to float; unparseable and non-finite cells become NaN (the declared invalid-value policy)."""
    if pd.api.types.is_bool_dtype(series):
        return series.astype(float)
    values = pd.to_numeric(series, errors="coerce")
    return values.replace([np.inf, -np.inf], np.nan).astype(float)


def infer_types(df: pd.DataFrame) -> dict[str, ColumnType]:
    types: dict[str, ColumnType] = {}
    for i, name in enumerate(df.columns):
        series = df.iloc[:, i]
        col_type = infer_column_type(series)
        if col_type is ColumnType.CATEGORICAL and series.dtype == object:
            present = series.dropna()
            present = present[present.astype(str).str.strip() != ""]
            # digit strings with leading zeros are identifiers (e.g. "00125"): reading them as numbers would merge "0123" and "123"
            has_leading_zeros = bool(len(present) and present.astype(str).str.strip().str.fullmatch(r"[+-]?0\d+").any())
            if len(present) and not has_leading_zeros:
                parsed = numeric_series(present).notna().mean()
                if parsed >= NUMERIC_LIKE_MIN_RATIO and parsed > 0:
                    col_type = ColumnType.NUMERIC
        types[str(name)] = col_type
    return types


def is_blank(series: pd.Series) -> pd.Series:
    """Missing = null/NaN or an empty/whitespace-only string."""
    blank = series.isna()
    if series.dtype == object:
        blank = blank | series.map(lambda v: isinstance(v, str) and v.strip() == "")
    return blank
