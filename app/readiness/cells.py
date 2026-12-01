"""Cell-level classification: null vs empty vs whitespace vs missing-marker vs real value."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

# Strings that *often* stand for "no value". They are reported and offered for conversion, never assumed.
MARKERS = frozenset({"na", "n/a", "n.a.", "#n/a", "nan", "null", "none", "nil", "missing", "unknown", "undefined", "-", "--", "?"})
# Markers that can also be a legitimate category/label (user must decide).
AMBIGUOUS_MARKERS = frozenset({"unknown", "missing", "none", "nil", "undefined", "-", "--", "?"})


@dataclass(frozen=True)
class CellMasks:
    null: pd.Series
    empty: pd.Series
    whitespace: pd.Series
    marker: pd.Series
    value: pd.Series  # real, non-marker content

    @property
    def missing(self) -> pd.Series:
        return self.null | self.empty | self.whitespace

    def counts(self) -> dict[str, int]:
        return {"null": int(self.null.sum()), "empty": int(self.empty.sum()), "whitespace": int(self.whitespace.sum()),
                "marker": int(self.marker.sum()), "value": int(self.value.sum())}


def classify(raw: pd.Series) -> CellMasks:
    """Vectorised classification of a raw (string or object) column."""
    obj = raw.astype(object)
    null = obj.isna()
    text = obj.where(~null, "").astype(str)
    stripped = text.str.strip()
    empty = ~null & (text == "")
    whitespace = ~null & (text != "") & (stripped == "")
    marker = ~null & ~empty & ~whitespace & stripped.str.lower().isin(MARKERS)
    value = ~(null | empty | whitespace | marker)
    return CellMasks(null, empty, whitespace, marker, value)


def stripped_values(raw: pd.Series, masks: CellMasks) -> pd.Series:
    """Trimmed strings of the real (non-missing, non-marker) cells."""
    return raw[masks.value].astype(str).str.strip()


def display(v: object) -> str | None:
    if v is None or (isinstance(v, float) and np.isnan(v)) or v is pd.NaT:
        return None
    return str(v)
