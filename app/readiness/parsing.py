"""Safe, explicit value parsers (numbers, booleans, dates). No arbitrary character stripping."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

CURRENCY = "₹$€£¥"
_PLAIN = r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?"
_THOU = r"[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?"
_NUM = rf"(?:{_THOU}|{_PLAIN})"

NUMBER_FORMATS = {
    "plain": rf"{_PLAIN}",
    "thousands_separator": rf"{_THOU}",
    "currency_prefix": rf"[+-]?[{CURRENCY}]\s?[+-]?{_NUM}",
    "currency_suffix": rf"{_NUM}\s?[{CURRENCY}]",
    "percent": rf"{_NUM}\s?%",
}
_INF = re.compile(r"^[+-]?(inf|infinity)$", re.I)
_LEADING_ZERO = re.compile(r"^[+-]?0\d+$")

# Supported date formats (strptime). Anything else is not offered or accepted.
DATE_FORMATS = [
    "%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%m-%d-%Y", "%d.%m.%Y", "%m.%d.%Y",
    "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y",
    "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M", "%d/%m/%Y %H:%M", "%m/%d/%Y %H:%M",
]
DATE_FORMAT_LABELS = {
    "%Y-%m-%d": "YYYY-MM-DD", "%Y/%m/%d": "YYYY/MM/DD", "%d/%m/%Y": "DD/MM/YYYY", "%m/%d/%Y": "MM/DD/YYYY", "%d-%m-%Y": "DD-MM-YYYY",
    "%m-%d-%Y": "MM-DD-YYYY", "%d.%m.%Y": "DD.MM.YYYY", "%m.%d.%Y": "MM.DD.YYYY", "%d %b %Y": "DD Mon YYYY", "%d %B %Y": "DD Month YYYY",
    "%b %d, %Y": "Mon DD, YYYY", "%B %d, %Y": "Month DD, YYYY", "%Y-%m-%d %H:%M:%S": "YYYY-MM-DD HH:MM:SS",
    "%Y-%m-%dT%H:%M:%S": "YYYY-MM-DDTHH:MM:SS", "%Y-%m-%d %H:%M": "YYYY-MM-DD HH:MM", "%d/%m/%Y %H:%M": "DD/MM/YYYY HH:MM", "%m/%d/%Y %H:%M": "MM/DD/YYYY HH:MM",
}
_DATE_HINT = re.compile(r"\d.*[-/. ,].*\d")
MIN_YEAR, MAX_YEAR = 1900, 2100
MAX_SAFE_INT = 2**53

BOOL_PAIRS = [("true", "false"), ("yes", "no"), ("y", "n"), ("t", "f"), ("on", "off"), ("1", "0")]


@dataclass
class NumberParse:
    parsed: pd.Series  # float, NaN where it could not be parsed (index = input index)
    formats: pd.Series  # format name per parsed value, "" otherwise
    failed: pd.Series  # bool: could not be parsed
    infinite: int = 0
    leading_zero: int = 0
    currency_symbols: set[str] = field(default_factory=set)
    has_percent: bool = False

    @property
    def n_parsed(self) -> int:
        return int(self.parsed.notna().sum())


def parse_numbers(vals: pd.Series) -> NumberParse:
    """Parse trimmed strings. Only the formats in NUMBER_FORMATS are accepted; nothing else is stripped."""
    n = len(vals)
    parsed = pd.Series(np.nan, index=vals.index, dtype=float)
    formats = pd.Series("", index=vals.index, dtype=object)
    if n == 0:
        return NumberParse(parsed, formats, pd.Series(dtype=bool))
    remaining = pd.Series(True, index=vals.index)
    for name, pattern in NUMBER_FORMATS.items():
        m = remaining & vals.str.fullmatch(pattern)
        if m.any():
            cleaned = vals[m].str.replace(rf"[{CURRENCY}%,\s]", "", regex=True)
            parsed[m] = pd.to_numeric(cleaned, errors="coerce")
            formats[m] = name
            remaining &= ~m
    ok = parsed.notna()
    inf = vals.str.fullmatch(_INF.pattern, flags=re.I)
    failed = ~ok
    symbols = set(ch for ch in "".join(vals[formats.str.startswith("currency")].head(500)) if ch in CURRENCY)
    return NumberParse(
        parsed=parsed, formats=formats, failed=failed, infinite=int((inf & failed).sum()),
        leading_zero=int(vals.str.fullmatch(_LEADING_ZERO.pattern).sum()), currency_symbols=symbols,
        has_percent=bool((formats == "percent").any()),
    )


def boolean_pair(vals: pd.Series, *, hint: bool) -> tuple[str, str] | None:
    """The (true_token, false_token) pair all values belong to (case-insensitive), or None. 1/0 requires a name hint."""
    lowered = set(vals.str.lower().unique())
    if len(lowered) != 2:
        return None
    for t, f in BOOL_PAIRS:
        if lowered == {t, f}:
            if (t, f) == ("1", "0") and not hint:
                return None
            return t, f
    return None


@dataclass
class DateDetection:
    formats: list[str]  # candidate formats that parse every sampled value (distinct interpretations only)
    best_ratio: float
    best_format: str | None
    ambiguous: bool


def _looks_like_dates(vals: pd.Series) -> bool:
    sample = vals.head(200)
    return len(sample) > 0 and bool(sample.str.fullmatch(_DATE_HINT.pattern).mean() >= 0.9) and bool(sample.str.len().between(6, 32).all())


def detect_dates(vals: pd.Series, sample_size: int = 1500) -> DateDetection | None:
    if len(vals) == 0 or not _looks_like_dates(vals):
        return None
    sample = vals.drop_duplicates().head(sample_size)
    results: dict[str, pd.Series] = {}
    for fmt in DATE_FORMATS:
        parsed = pd.to_datetime(sample, format=fmt, errors="coerce")
        results[fmt] = parsed
    ratios = {f: float(r.notna().mean()) for f, r in results.items()}
    best_ratio = max(ratios.values())
    if best_ratio < 0.5:
        return None
    top = [f for f, r in ratios.items() if r == best_ratio]
    # collapse formats whose parsed output is identical (e.g. DMY and MDY when every day <= 12 would NOT be identical; this removes true duplicates)
    distinct: list[str] = []
    for f in top:
        if not any(results[f].equals(results[g]) for g in distinct):
            distinct.append(f)
    return DateDetection(formats=distinct, best_ratio=best_ratio, best_format=distinct[0], ambiguous=len(distinct) > 1)


def parse_dates(vals: pd.Series, fmt: str) -> pd.Series:
    return pd.to_datetime(vals, format=fmt, errors="coerce")
