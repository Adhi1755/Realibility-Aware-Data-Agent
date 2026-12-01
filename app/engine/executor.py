"""Deterministic pandas executor for validated plans. No eval/exec; every operation is a fixed code path."""

from __future__ import annotations

import math
import re
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats as sps

from app.engine.plan import Aggregation, Filter, FilterOp, Operation, QueryPlan, TimeGrain
from app.engine.record import Accounting, Chart, Computation, Headline, Method, Result, Step, Table
from app.engine.typing_ import is_blank, numeric_series
from app.schemas.profile import ColumnType
from app.services.profiling import BOOLEAN_TOKENS, TRUE_TOKENS

MAX_TABLE_ROWS = 200
MIN_CORRELATION_PAIRS = 3
HISTOGRAM_MAX_BINS = 20
EXAMPLE_ROWS = 5

POLICIES = {
    "missing_values": "Missing = null/NaN or an empty/whitespace-only string.",
    "invalid_numbers": "Numeric columns: text that cannot be read as a finite number is excluded and counted as invalid.",
    "filters": "A row with a missing value never matches a comparison filter (including ne / not_in).",
    "text_matching": "Text filters (eq, ne, in, not_in, contains) are case-insensitive and whitespace-trimmed; grouping is case-sensitive.",
}


def _clean(v: Any) -> Any:
    """JSON-safe scalar."""
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating, float)):
        f = float(v)
        return f if math.isfinite(f) else None
    if isinstance(v, (np.bool_,)):
        return bool(v)
    return v


def fmt(value: float | int | None, digits: int = 2) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, int) or float(value).is_integer() and abs(value) < 1e15:
        return f"{int(value):,}"
    return f"{value:,.{digits}f}"


def to_bool_series(series: pd.Series) -> pd.Series:
    """True/False/NaN (object) from bool dtype or yes/no/true/false tokens."""
    if pd.api.types.is_bool_dtype(series):
        return series.astype(object)

    def conv(v: Any) -> Any:
        if v is None or (isinstance(v, float) and math.isnan(v)):
            return np.nan
        if isinstance(v, (bool, np.bool_)):
            return bool(v)
        s = str(v).strip().lower()
        if s in TRUE_TOKENS:
            return True
        if s in BOOLEAN_TOKENS:
            return False
        return np.nan

    return series.map(conv).astype(object)


def datetime_series(series: pd.Series) -> pd.Series:
    if pd.api.types.is_datetime64_any_dtype(series):
        return series
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return pd.to_datetime(series, errors="coerce", format="mixed")


def _text(series: pd.Series) -> pd.Series:
    """Trimmed text; missing stays NaN."""
    out = series.astype(object).where(~is_blank(series), np.nan)
    return out.map(lambda v: v if isinstance(v, float) and math.isnan(v) else str(v).strip())


def _filter_mask(df: pd.DataFrame, f: Filter, ctype: ColumnType) -> pd.Series:
    col = df[f.column]
    blank = is_blank(col)
    if f.op is FilterOp.IS_NULL:
        if ctype is ColumnType.NUMERIC:
            return blank | numeric_series(col).isna()
        return blank
    if f.op is FilterOp.NOT_NULL:
        if ctype is ColumnType.NUMERIC:
            return ~(blank | numeric_series(col).isna())
        return ~blank
    values = f.value if isinstance(f.value, list) else [f.value]
    if ctype is ColumnType.NUMERIC:
        s = numeric_series(col)
        v = float(values[0])
        match f.op:
            case FilterOp.EQ: return s == v
            case FilterOp.NE: return s.notna() & (s != v)
            case FilterOp.GT: return s > v
            case FilterOp.GTE: return s >= v
            case FilterOp.LT: return s < v
            case FilterOp.LTE: return s <= v
            case FilterOp.IN: return s.isin([float(x) for x in values])
            case FilterOp.NOT_IN: return s.notna() & ~s.isin([float(x) for x in values])
    elif ctype is ColumnType.DATETIME:
        s = datetime_series(col)
        v = pd.Timestamp(values[0])
        match f.op:
            case FilterOp.EQ: return s == v
            case FilterOp.NE: return s.notna() & (s != v)
            case FilterOp.GT: return s > v
            case FilterOp.GTE: return s >= v
            case FilterOp.LT: return s < v
            case FilterOp.LTE: return s <= v
    elif ctype is ColumnType.BOOLEAN:
        b = to_bool_series(col)
        want = bool(values[0])
        eq = b.map(lambda x: isinstance(x, bool) and x is want).astype(bool)
        known = b.map(lambda x: isinstance(x, bool)).astype(bool)
        return eq if f.op is FilterOp.EQ else (known & ~eq)
    else:
        t = _text(col)
        low = t.map(lambda x: x.lower() if isinstance(x, str) else x)
        needles = [str(x).strip().lower() for x in values]
        known = low.map(lambda x: isinstance(x, str))
        match f.op:
            case FilterOp.EQ: return low == needles[0]
            case FilterOp.NE: return known & (low != needles[0])
            case FilterOp.IN: return low.isin(needles)
            case FilterOp.NOT_IN: return known & ~low.isin(needles)
            case FilterOp.CONTAINS: return known & low.map(lambda x: isinstance(x, str) and needles[0] in x)
    raise ValueError(f"unsupported filter {f.op} on {ctype}")  # unreachable after validation


def describe_filter(f: Filter) -> str:
    sym = {"eq": "=", "ne": "≠", "gt": ">", "gte": "≥", "lt": "<", "lte": "≤", "in": "in", "not_in": "not in", "contains": "contains"}
    if f.op is FilterOp.IS_NULL:
        return f"{f.column} is missing"
    if f.op is FilterOp.NOT_NULL:
        return f"{f.column} is present"
    return f"{f.column} {sym[f.op.value]} {f.value}"


class _Run:
    def __init__(self, df: pd.DataFrame, plan: QueryPlan, types: dict[str, ColumnType]) -> None:
        self.df, self.plan, self.types = df, plan, types
        self.steps: list[Step] = []
        self.limitations: list[str] = []
        self.total = len(df)
        self.excluded: dict[str, int] = {}

    def step(self, kind: str, label: str, detail: dict | None = None, rows_in: int | None = None,
             rows_out: int | None = None, columns: list[str] | None = None) -> None:
        self.steps.append(Step(id=f"s{len(self.steps) + 1}", kind=kind, label=label, detail=detail or {},
                               rows_in=rows_in, rows_out=rows_out, columns=columns or []))

    def exclude(self, reason: str, count: int) -> None:
        if count:
            self.excluded[reason] = self.excluded.get(reason, 0) + int(count)

    def apply_filters(self) -> pd.DataFrame:
        frame = self.df
        for f in self.plan.filters:
            mask = _filter_mask(frame, f, self.types[f.column]).fillna(False).astype(bool)
            before = len(frame)
            frame = frame[mask]
            self.step("filter", f"Keep rows where {describe_filter(f)}",
                      {"column": f.column, "op": f.op.value, "value": f.value}, before, len(frame), [f.column])
        self.exclude("filtered_out", self.total - len(frame))
        self.after_filters = len(frame)
        return frame

    def columns_used(self, names: list[str]) -> list[dict[str, str]]:
        seen: list[str] = []
        for n in names:
            if n and n not in seen:
                seen.append(n)
        return [{"name": n, "type": self.types[n].value} for n in seen]

    def accounting(self, used: int) -> Accounting:
        return Accounting(rows_total=self.total, rows_after_filters=self.after_filters, rows_used=used, excluded=dict(self.excluded))


def _agg_series(values: pd.Series, agg: Aggregation) -> float | int:
    match agg:
        case Aggregation.SUM: return float(values.sum())
        case Aggregation.MEAN: return float(values.mean())
        case Aggregation.MEDIAN: return float(values.median())
        case Aggregation.MIN: return float(values.min())
        case Aggregation.MAX: return float(values.max())
        case Aggregation.COUNT: return int(values.count())
        case Aggregation.NUNIQUE: return int(values.nunique())
    raise ValueError(agg)


AGG_FORMULA = {
    "sum": "Σ xᵢ", "mean": "(Σ xᵢ) / n", "median": "middle value of the sorted xᵢ (mean of the two middle values if n is even)",
    "min": "min xᵢ", "max": "max xᵢ", "count": "number of eligible rows", "nunique": "number of distinct eligible values",
}


def _metric_values(run: _Run, frame: pd.DataFrame, metric: str | None, agg: Aggregation) -> tuple[pd.DataFrame, pd.Series]:
    """Apply the metric eligibility policy; return (eligible frame, metric values)."""
    if metric is None:  # count of rows
        return frame, pd.Series(np.ones(len(frame)), index=frame.index)
    col = frame[metric]
    blank = is_blank(col)
    if agg in (Aggregation.COUNT, Aggregation.NUNIQUE) and run.types[metric] is not ColumnType.NUMERIC:
        run.exclude("missing_metric", int(blank.sum()))
        keep = ~blank
        run.step("transform", f"Exclude rows where {metric} is missing", {"policy": "missing_values"},
                 len(frame), int(keep.sum()), [metric])
        return frame[keep], _text(col)[keep] if run.types[metric] is not ColumnType.BOOLEAN else col[keep]
    num = numeric_series(col)
    invalid = ~blank & num.isna()
    run.exclude("invalid_metric", int(invalid.sum()))
    run.exclude("missing_metric", int(blank.sum()))
    keep = num.notna()
    run.step("transform", f"Read {metric} as numbers; exclude missing and non-numeric values",
             {"policy": "invalid_numbers", "missing": int(blank.sum()), "invalid": int(invalid.sum())},
             len(frame), int(keep.sum()), [metric])
    if invalid.sum():
        run.limitations.append(f"{int(invalid.sum())} value(s) in '{metric}' could not be read as numbers and were excluded.")
    if blank.sum():
        run.limitations.append(f"{int(blank.sum())} row(s) had no value in '{metric}' and were excluded.")
    return frame[keep], num[keep]


def _group_labels(series: pd.Series, ctype: ColumnType) -> pd.Series:
    if ctype is ColumnType.BOOLEAN:
        return to_bool_series(series).map(lambda v: ("true" if v else "false") if isinstance(v, bool) else np.nan)
    return _text(series)


def _insufficient(run: _Run, reason: str, method: Method, cols: list[str], eligible: int = 0) -> Computation:
    run.step("result", "No result: " + reason)
    return Computation(result=None, steps=run.steps, accounting=run.accounting(eligible), method=method,
                       columns_used=run.columns_used(cols), limitations=run.limitations, insufficient_reason=reason)


def _bar(table_labels: list[str], values: list[Any], x: str, y: str) -> Chart:
    return Chart(type="bar", x_label=x, y_label=y, labels=[str(v) for v in table_labels], values=[_clean(v) for v in values])


def _run_aggregate(run: _Run) -> Computation:
    p = run.plan
    agg = p.aggregation
    assert agg is not None
    cols = [p.metric] if p.metric else []
    method = Method(name=f"{agg.value} of {p.metric or 'rows'}", formula=AGG_FORMULA[agg.value],
                    assumptions=["Each row is one observation."], policies=POLICIES)
    frame = run.apply_filters()
    frame, values = _metric_values(run, frame, p.metric, agg)
    used = len(frame)
    if used == 0:
        return _insufficient(run, "No rows remain after the filters and missing/invalid-value exclusions.", method, cols + [f.column for f in p.filters])
    value = _agg_series(values, agg) if p.metric else int(used)
    label = f"{agg.value} of {p.metric}" if p.metric else "Number of rows"
    run.step("calculation", f"Compute {label}", {"aggregation": agg.value, "formula": method.formula}, used, 1, cols)
    headline = Headline(label=label, value=_clean(value), display=fmt(value))
    result = Result(kind="scalar", headline=headline)
    run.step("result", f"{label} = {headline.display}", {"value": _clean(value)}, used, 1)
    return Computation(result=result, steps=run.steps, accounting=run.accounting(used), method=method,
                       columns_used=run.columns_used(cols + [f.column for f in p.filters]), limitations=run.limitations)


def _run_group(run: _Run) -> Computation:
    p = run.plan
    agg, gcol = p.aggregation, p.group_by
    assert agg is not None and gcol is not None
    cols = [gcol] + ([p.metric] if p.metric else [])
    desc = p.sort != "asc"
    method = Method(
        name=f"{agg.value} of {p.metric or 'rows'} by {gcol}",
        formula=AGG_FORMULA[agg.value] + f", computed separately for each {gcol}",
        assumptions=["Each row belongs to exactly one group.", "Groups are the distinct trimmed values of the grouping column (case-sensitive)."],
        policies=POLICIES,
    )
    frame = run.apply_filters()
    labels = _group_labels(frame[gcol], run.types[gcol])
    missing_group = labels.isna()
    run.exclude("missing_group", int(missing_group.sum()))
    run.step("transform", f"Exclude rows where {gcol} is missing", {"policy": "missing_values"}, len(frame), int((~missing_group).sum()), [gcol])
    frame, labels = frame[~missing_group], labels[~missing_group]
    frame, values = _metric_values(run, frame, p.metric, agg)
    labels = labels.loc[frame.index]
    used = len(frame)
    if used == 0:
        return _insufficient(run, "No rows remain after the filters and missing/invalid-value exclusions.", method, cols + [f.column for f in p.filters])
    grouped = pd.DataFrame({"g": labels.values, "v": values.values}).groupby("g", sort=False)["v"]
    if agg is Aggregation.COUNT:
        agg_values = grouped.size() if p.metric is None else grouped.count()
    elif agg is Aggregation.NUNIQUE:
        agg_values = grouped.nunique()
    else:
        agg_values = grouped.agg(agg.value)
    sizes = grouped.size()
    table = pd.DataFrame({"group": agg_values.index, "value": agg_values.values, "rows": sizes.reindex(agg_values.index).values})
    if p.min_group_size:
        small = table["rows"] < p.min_group_size
        if small.any():
            removed_rows = int(table.loc[small, "rows"].sum())
            run.exclude("small_group", removed_rows)
            run.limitations.append(f"{int(small.sum())} group(s) with fewer than {p.min_group_size} rows were left out of the ranking: averages from so few rows are unreliable.")
            table = table[~small]
            used -= removed_rows
        if table.empty:
            return _insufficient(run, f"Every group has fewer than {p.min_group_size} rows, so no ranking can be trusted.", method, cols + [f.column for f in p.filters])
    table = table.sort_values(["value", "group"], ascending=[not desc, True], kind="mergesort").reset_index(drop=True)
    n_groups = len(table)
    run.step("transform", f"Group by {gcol}", {"groups": n_groups}, used, n_groups, cols)
    run.step("calculation", f"Compute {agg.value} of {p.metric or 'rows'} per {gcol}", {"aggregation": agg.value, "formula": method.formula}, used, n_groups, cols)
    cols_out = ["group", "value", "rows"]
    if p.include_share:
        total = float(table["value"].sum())
        table["share_pct"] = table["value"] / total * 100.0 if total else np.nan
        cols_out.append("share_pct")
    run.step("transform", f"Sort by value ({'descending' if desc else 'ascending'}), ties by group name", {"sort": "desc" if desc else "asc"}, n_groups, n_groups)
    limit = p.limit if p.limit else MAX_TABLE_ROWS
    shown = table.head(min(limit, MAX_TABLE_ROWS))
    truncated = n_groups > len(shown)
    if truncated:
        run.step("transform", f"Keep the first {len(shown)} of {n_groups} groups", {"limit": len(shown)}, n_groups, len(shown))
    rows = [[_clean(r[c]) for c in cols_out] for _, r in shown.iterrows()]
    first = table.iloc[0]
    label = f"{agg.value} of {p.metric}" if p.metric else "Number of rows"
    # winner = highest value, loser = lowest value, regardless of display sort order.
    top = table.sort_values(["value", "group"], ascending=[False, True], kind="mergesort").iloc[0]
    bottom = table.sort_values(["value", "group"], ascending=[True, True], kind="mergesort").iloc[0]
    result = Result(
        kind="table",
        headline=Headline(label=f"{label} — {'highest' if desc else 'lowest'}: {first['group']}", value=_clean(first["value"]), display=fmt(first["value"])),
        table=Table(columns=cols_out, rows=rows, truncated=truncated),
        chart=_bar([r[0] for r in rows], [r[1] for r in rows], gcol, label),
        extra={
            "group_count": n_groups,
            "highest": {"group": top["group"], "value": _clean(top["value"])},
            "lowest": {"group": bottom["group"], "value": _clean(bottom["value"])},
            "sort": "desc" if desc else "asc",
            "value_label": label,
            "tied_for_highest": int((table["value"] == top["value"]).sum()),
            **({"total_across_groups": _clean(table["value"].sum())} if agg in (Aggregation.SUM, Aggregation.COUNT) else {}),
        },
    )
    run.step("result", f"{n_groups} group(s); first: {first['group']} ({fmt(first['value'])})", {"groups": n_groups}, n_groups, len(shown))
    if truncated:
        run.limitations.append(f"Showing {len(shown)} of {n_groups} groups; totals and shares use all {n_groups}.")
    return Computation(result=result, steps=run.steps, accounting=run.accounting(used), method=method,
                       columns_used=run.columns_used(cols + [f.column for f in p.filters]), limitations=run.limitations)


def _bucket(ts: pd.Series, grain: TimeGrain) -> pd.Series:
    match grain:
        case TimeGrain.DAY: return ts.dt.strftime("%Y-%m-%d")
        case TimeGrain.WEEK: return (ts - pd.to_timedelta(ts.dt.weekday, unit="D")).dt.strftime("%Y-%m-%d")
        case TimeGrain.MONTH: return ts.dt.strftime("%Y-%m")
        case TimeGrain.QUARTER: return ts.dt.year.astype(str) + "-Q" + ts.dt.quarter.astype(str)
        case TimeGrain.YEAR: return ts.dt.year.astype(str)
    raise ValueError(grain)


def _run_time(run: _Run) -> Computation:
    p = run.plan
    agg, dcol, grain = p.aggregation, p.date_column, p.time_grain
    assert agg is not None and dcol is not None and grain is not None
    cols = [dcol] + ([p.metric] if p.metric else [])
    method = Method(
        name=f"{agg.value} of {p.metric or 'rows'} per {grain.value}",
        formula=AGG_FORMULA[agg.value] + f", computed separately for each {grain.value}",
        assumptions=["Dates are interpreted as written (no time-zone conversion).", "Weeks start on Monday and are labelled by that Monday."],
        policies=POLICIES,
    )
    frame = run.apply_filters()
    ts = datetime_series(frame[dcol])
    no_date = ts.isna()
    run.exclude("missing_date", int(no_date.sum()))
    run.step("transform", f"Parse {dcol} as dates; exclude rows without a valid date", {"policy": "missing_values"},
             len(frame), int((~no_date).sum()), [dcol])
    if no_date.sum():
        run.limitations.append(f"{int(no_date.sum())} row(s) had a missing or unreadable date in '{dcol}' and were excluded.")
    raw_dates = frame[dcol][~no_date]
    if raw_dates.dtype == object and raw_dates.astype(str).str.match(r"^\s*(0?[1-9]|1[0-2])[/.-](0?[1-9]|1[0-2])[/.-]\d{2,4}\s*$").any():
        run.limitations.append("Some dates like 05/02/2024 are ambiguous (day/month or month/day); they were read month-first.")
    frame, ts = frame[~no_date], ts[~no_date]
    frame, values = _metric_values(run, frame, p.metric, agg)
    ts = ts.loc[frame.index]
    used = len(frame)
    if used == 0:
        return _insufficient(run, "No rows remain after the filters and missing/invalid-value exclusions.", method, cols + [f.column for f in p.filters])
    buckets = _bucket(ts, grain)
    grouped = pd.DataFrame({"b": buckets.values, "v": values.values}).groupby("b", sort=True)["v"]
    if agg is Aggregation.COUNT:
        agg_values = grouped.size() if p.metric is None else grouped.count()
    elif agg is Aggregation.NUNIQUE:
        agg_values = grouped.nunique()
    else:
        agg_values = grouped.agg(agg.value)
    sizes = grouped.size()
    run.step("transform", f"Bucket dates by {grain.value}", {"periods": len(agg_values)}, used, len(agg_values), [dcol])
    run.step("calculation", f"Compute {agg.value} of {p.metric or 'rows'} per {grain.value}", {"aggregation": agg.value}, used, len(agg_values), cols)
    periods = list(agg_values.index)
    vals = [_clean(v) for v in agg_values.values]
    shown = min(len(periods), MAX_TABLE_ROWS)
    rows = [[periods[i], vals[i], int(sizes.iloc[i])] for i in range(shown)]
    label = f"{agg.value} of {p.metric}" if p.metric else "Number of rows"
    first_v, last_v = vals[0], vals[-1]
    change = None if len(vals) < 2 else last_v - first_v
    pct = None if change is None or first_v in (0, None) else change / abs(first_v) * 100.0
    peak_i = max(range(len(vals)), key=lambda i: (vals[i], -i))
    trough_i = min(range(len(vals)), key=lambda i: (vals[i], i))
    result = Result(
        kind="table",
        headline=Headline(label=f"{label} per {grain.value} — peak: {periods[peak_i]}", value=vals[peak_i], display=fmt(vals[peak_i])),
        table=Table(columns=["period", "value", "rows"], rows=rows, truncated=len(periods) > shown),
        chart=Chart(type="line", x_label=grain.value, y_label=label, labels=[str(x) for x in periods[:shown]], values=vals[:shown]),
        extra={
            "period_count": len(periods), "value_label": label, "grain": grain.value,
            "first": {"period": periods[0], "value": first_v}, "last": {"period": periods[-1], "value": last_v},
            "change": _clean(change), "change_pct": _clean(pct),
            "peak": {"period": periods[peak_i], "value": vals[peak_i]}, "trough": {"period": periods[trough_i], "value": vals[trough_i]},
        },
    )
    run.step("result", f"{len(periods)} period(s) from {periods[0]} to {periods[-1]}", {"periods": len(periods)}, len(periods), shown)
    if len(periods) > shown:
        run.limitations.append(f"Showing the first {shown} of {len(periods)} periods.")
    if pct is None and change is not None:
        run.limitations.append("Percentage change is undefined because the first period's value is 0.")
    return Computation(result=result, steps=run.steps, accounting=run.accounting(used), method=method,
                       columns_used=run.columns_used(cols + [f.column for f in p.filters]), limitations=run.limitations)


def _run_missing(run: _Run) -> Computation:
    p = run.plan
    cols = p.columns or list(run.df.columns)
    method = Method(name="missing values per column", formula="missing % = missing cells / rows × 100 (denominator = rows after filters)",
                    assumptions=[], policies={"missing_values": POLICIES["missing_values"]})
    frame = run.apply_filters()
    n = len(frame)
    if n == 0:
        return _insufficient(run, "No rows remain after the filters.", method, cols)
    rows = []
    for c in cols:
        miss = int(is_blank(frame[c]).sum())
        rows.append([c, miss, _clean(miss / n * 100.0)])
    rows.sort(key=lambda r: (-r[1], r[0]))
    total_missing = sum(r[1] for r in rows)
    run.step("calculation", "Count missing cells per column", {"columns": len(cols), "denominator": n}, n, len(rows), cols)
    shown = rows[:MAX_TABLE_ROWS]
    result = Result(
        kind="table",
        headline=Headline(label="Missing cells", value=total_missing, display=fmt(total_missing)),
        table=Table(columns=["column", "missing", "missing_pct"], rows=shown, truncated=len(rows) > len(shown)),
        chart=_bar([r[0] for r in shown], [r[1] for r in shown], "column", "missing cells"),
        extra={"rows_considered": n, "columns_checked": len(cols), "columns_with_missing": sum(1 for r in rows if r[1] > 0), "worst": rows[0][0] if rows and rows[0][1] else None},
    )
    run.step("result", f"{total_missing} missing cell(s) across {len(cols)} column(s)", {"missing": total_missing}, n, len(shown))
    return Computation(result=result, steps=run.steps, accounting=run.accounting(n), method=method,
                       columns_used=run.columns_used(cols + [f.column for f in p.filters]), limitations=run.limitations)


def _row_key(frame: pd.DataFrame, cols: list[str]) -> pd.Series:
    return frame[cols].astype(object).where(frame[cols].notna(), None).apply(lambda r: tuple(r), axis=1)


def _run_duplicates(run: _Run) -> Computation:
    p = run.plan
    cols = p.columns or list(run.df.columns)
    scope = "all columns" if not p.columns else ", ".join(cols)
    method = Method(name=f"duplicate rows on {scope}",
                    formula="a row is a duplicate if an earlier row has identical values on the compared columns (first occurrence is kept)",
                    assumptions=["Missing values compare equal to each other."], policies={"missing_values": POLICIES["missing_values"]})
    frame = run.apply_filters()
    n = len(frame)
    if n == 0:
        return _insufficient(run, "No rows remain after the filters.", method, cols)
    keys = _row_key(frame, cols)
    dup_mask = keys.duplicated(keep="first")
    all_copies = keys.duplicated(keep=False)
    dups = int(dup_mask.sum())
    groups = int(keys[all_copies].nunique()) if all_copies.any() else 0
    run.step("calculation", "Find rows identical to an earlier row", {"compared_columns": cols, "denominator": n}, n, dups, cols)
    examples = []
    for idx in list(keys[dup_mask].index)[:EXAMPLE_ROWS]:
        examples.append([int(frame.index.get_loc(idx))] + [None if (isinstance(v, float) and math.isnan(v)) or v is None else str(v)[:80] for v in frame.loc[idx, cols[:8]].tolist()])
    result = Result(
        kind="table",
        headline=Headline(label="Duplicate rows", value=dups, display=fmt(dups)),
        table=Table(columns=["row_position"] + cols[:8], rows=examples, truncated=dups > len(examples)),
        extra={"rows_considered": n, "duplicate_rows": dups, "duplicate_pct": _clean(dups / n * 100.0), "groups": groups,
               "rows_involved": int(all_copies.sum()), "compared_columns": cols, "examples_shown": len(examples)},
    )
    run.step("result", f"{dups} duplicate row(s) in {groups} group(s)", {"duplicates": dups}, n, dups)
    return Computation(result=result, steps=run.steps, accounting=run.accounting(n), method=method,
                       columns_used=run.columns_used(cols + [f.column for f in p.filters]), limitations=run.limitations)


def _run_info(run: _Run) -> Computation:
    method = Method(name="dataset overview", formula="row and column counts; per-column type inferred from the values",
                    assumptions=[], policies={"missing_values": POLICIES["missing_values"]})
    frame = run.df
    run.after_filters = len(frame)
    rows = []
    for c in frame.columns:
        s = frame[c]
        rows.append([str(c), run.types[str(c)].value, int((~is_blank(s)).sum()), int(is_blank(s).sum()), int(s[~is_blank(s)].astype(str).nunique())])
    run.step("calculation", "Count rows and describe columns", {"rows": len(frame), "columns": len(rows)}, len(frame), len(rows))
    result = Result(
        kind="table",
        headline=Headline(label="Rows × columns", value=f"{len(frame)} × {len(rows)}", display=f"{fmt(len(frame))} × {len(rows)}"),
        table=Table(columns=["column", "type", "non_missing", "missing", "distinct"], rows=rows[:MAX_TABLE_ROWS], truncated=len(rows) > MAX_TABLE_ROWS),
        extra={"row_count": len(frame), "column_count": len(rows)},
    )
    run.step("result", f"{len(frame)} rows, {len(rows)} columns")
    return Computation(result=result, steps=run.steps, accounting=run.accounting(len(frame)), method=method,
                       columns_used=run.columns_used([r[0] for r in rows][:MAX_TABLE_ROWS]), limitations=run.limitations)


def _histogram(values: np.ndarray) -> tuple[list[float], list[int]]:
    n = len(values)
    bins = int(min(HISTOGRAM_MAX_BINS, max(5, math.ceil(math.sqrt(n)))))
    if float(values.min()) == float(values.max()):
        return [float(values.min()), float(values.max())], [n]
    counts, edges = np.histogram(values, bins=bins)
    return [float(e) for e in edges], [int(c) for c in counts]


def _run_distribution(run: _Run) -> Computation:
    p = run.plan
    m = p.metric
    assert m is not None
    ctype = run.types[m]
    method = Method(name=f"distribution of {m}", formula="summary statistics and a histogram/frequency table of the eligible values",
                    assumptions=["Sample standard deviation uses n−1."], policies=POLICIES)
    frame = run.apply_filters()
    if ctype is ColumnType.NUMERIC:
        frame, values = _metric_values(run, frame, m, Aggregation.MEAN)
        n = len(frame)
        if n == 0:
            return _insufficient(run, "No numeric values remain after the filters and exclusions.", method, [m])
        arr = values.to_numpy(dtype=float)
        edges, counts = _histogram(arr)
        stats = {"count": n, "mean": float(arr.mean()), "median": float(np.median(arr)), "std": float(arr.std(ddof=1)) if n > 1 else None,
                 "min": float(arr.min()), "q1": float(np.percentile(arr, 25)), "q3": float(np.percentile(arr, 75)), "max": float(arr.max())}
        run.step("calculation", f"Summarise {m} and bin it into {len(counts)} bin(s)", {"bins": len(counts)}, n, len(counts), [m])
        labels = [f"{fmt(edges[i], 2)}–{fmt(edges[i + 1], 2)}" for i in range(len(counts))] if len(edges) > 2 or len(counts) > 1 else [fmt(edges[0], 2)]
        rows = [[labels[i], counts[i]] for i in range(len(counts))]
        result = Result(
            kind="profile", headline=Headline(label=f"Median of {m}", value=stats["median"], display=fmt(stats["median"])),
            table=Table(columns=["bin", "count"], rows=rows),
            chart=Chart(type="histogram", x_label=m, y_label="rows", labels=labels, values=[float(c) for c in counts]),
            extra={"stats": {k: _clean(v) for k, v in stats.items()}, "bin_edges": edges, "kind": "numeric"},
        )
        run.step("result", f"n={n}, median={fmt(stats['median'])}", {}, n, len(rows))
        return Computation(result=result, steps=run.steps, accounting=run.accounting(n), method=method,
                           columns_used=run.columns_used([m] + [f.column for f in p.filters]), limitations=run.limitations)
    if ctype is ColumnType.DATETIME:
        ts = datetime_series(frame[m])
        bad = ts.isna()
        run.exclude("missing_date", int(bad.sum()))
        frame, ts = frame[~bad], ts[~bad]
        n = len(frame)
        if n == 0:
            return _insufficient(run, "No valid dates remain after the filters.", method, [m])
        run.step("calculation", f"Find the earliest and latest {m}", {}, n, 2, [m])
        span = (ts.max() - ts.min()).total_seconds() / 86400
        rows = [["earliest", ts.min().isoformat()], ["latest", ts.max().isoformat()], ["span_days", _clean(round(span, 2))], ["valid_dates", n]]
        result = Result(kind="profile", headline=Headline(label=f"Date span of {m} (days)", value=_clean(round(span, 2)), display=fmt(round(span, 2))),
                        table=Table(columns=["statistic", "value"], rows=rows),
                        extra={"kind": "datetime", "earliest": ts.min().isoformat(), "latest": ts.max().isoformat(), "span_days": _clean(span), "count": n})
        run.step("result", f"{ts.min().date()} to {ts.max().date()}", {}, n, 2)
        return Computation(result=result, steps=run.steps, accounting=run.accounting(n), method=method,
                           columns_used=run.columns_used([m] + [f.column for f in p.filters]), limitations=run.limitations)
    labels_s = _group_labels(frame[m], ctype)
    miss = labels_s.isna()
    run.exclude("missing_metric", int(miss.sum()))
    run.step("transform", f"Exclude rows where {m} is missing", {"policy": "missing_values"}, len(frame), int((~miss).sum()), [m])
    if miss.sum():
        run.limitations.append(f"{int(miss.sum())} row(s) had no value in '{m}' and were excluded.")
    labels_s = labels_s[~miss]
    n = len(labels_s)
    if n == 0:
        return _insufficient(run, "No values remain after the filters and exclusions.", method, [m])
    counts = labels_s.value_counts()
    ordered = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    top = ordered[: (p.limit or 10)]
    rows = [[k, int(c), _clean(c / n * 100.0)] for k, c in top]
    rest = n - sum(r[1] for r in rows)
    if rest:
        rows.append(["(all other values)", rest, _clean(rest / n * 100.0)])
    run.step("calculation", f"Count occurrences of each value of {m}", {"distinct": len(ordered), "denominator": n}, n, len(rows), [m])
    result = Result(
        kind="profile", headline=Headline(label=f"Most common {m}: {ordered[0][0]}", value=int(ordered[0][1]), display=fmt(int(ordered[0][1]))),
        table=Table(columns=["value", "count", "pct"], rows=rows),
        chart=_bar([r[0] for r in rows], [r[1] for r in rows], m, "rows"),
        extra={"kind": "categorical", "distinct": len(ordered), "count": n, "top": {"value": ordered[0][0], "count": int(ordered[0][1])}, "shown": len(top)},
    )
    run.step("result", f"{len(ordered)} distinct value(s); most common {ordered[0][0]}", {}, n, len(rows))
    return Computation(result=result, steps=run.steps, accounting=run.accounting(n), method=method,
                       columns_used=run.columns_used([m] + [f.column for f in p.filters]), limitations=run.limitations)


def fisher_ci(r: float, n: int, method: str, level: float = 0.95) -> tuple[float, float] | None:
    if n <= 3 or abs(r) >= 1:
        return None
    se = math.sqrt((1 + r * r / 2) / (n - 3)) if method == "spearman" else 1 / math.sqrt(n - 3)
    z = math.atanh(r)
    crit = sps.norm.ppf(0.5 + level / 2)
    return math.tanh(z - crit * se), math.tanh(z + crit * se)


def strength_label(r: float) -> str:
    a = abs(r)
    return "negligible" if a < 0.1 else "weak" if a < 0.3 else "moderate" if a < 0.5 else "strong" if a < 0.7 else "very strong"


def _run_correlation(run: _Run) -> Computation:
    p = run.plan
    a, b = p.columns or [None, None]
    assert a and b
    meth = (p.correlation_method.value if p.correlation_method else "pearson")
    method = Method(
        name=f"{meth} correlation of {a} and {b}",
        formula="r = Σ(xᵢ−x̄)(yᵢ−ȳ) / √(Σ(xᵢ−x̄)² Σ(yᵢ−ȳ)²)" + (" on the ranks of x and y" if meth == "spearman" else ""),
        assumptions=["Observations are independent.", "Pearson measures linear association; Spearman measures monotonic association.",
                     "Correlation describes association only; it does not show that one variable causes the other."],
        policies={**POLICIES, "missing_pairs": "Pairwise deletion: a row is used only if both columns have valid numbers."},
    )
    frame = run.apply_filters()
    x, y = numeric_series(frame[a]), numeric_series(frame[b])
    bad = is_blank(frame[a]) | is_blank(frame[b]) | x.isna() | y.isna()
    run.exclude("missing_pair", int(bad.sum()))
    run.step("transform", f"Keep rows where both {a} and {b} are valid numbers", {"policy": "missing_pairs"}, len(frame), int((~bad).sum()), [a, b])
    if bad.sum():
        run.limitations.append(f"{int(bad.sum())} row(s) were excluded because {a} or {b} was missing or not numeric.")
    x, y = x[~bad], y[~bad]
    n = len(x)
    cols = [a, b] + [f.column for f in p.filters]
    if n < MIN_CORRELATION_PAIRS:
        return _insufficient(run, f"Only {n} complete pair(s); at least {MIN_CORRELATION_PAIRS} are needed.", method, cols, n)
    if x.nunique() < 2 or y.nunique() < 2:
        return _insufficient(run, "One of the columns is constant among the eligible rows, so correlation is undefined.", method, cols, n)
    if meth == "spearman":
        r, pval = sps.spearmanr(x.to_numpy(), y.to_numpy())
    else:
        r, pval = sps.pearsonr(x.to_numpy(), y.to_numpy())
    r, pval = float(r), float(pval)
    ci = fisher_ci(r, n, meth)
    run.step("calculation", f"Compute {meth} correlation", {"method": meth, "n": n}, n, 1, [a, b])
    direction = "positive" if r > 0 else "negative" if r < 0 else "none"
    result = Result(
        kind="association",
        headline=Headline(label=f"{meth.title()} r between {a} and {b}", value=_clean(r), display=f"{r:.3f}"),
        table=Table(columns=["statistic", "value"], rows=[["r", _clean(r)], ["p_value", _clean(pval)], ["n", n],
                                                           ["ci95_lower", _clean(ci[0]) if ci else None], ["ci95_upper", _clean(ci[1]) if ci else None]]),
        extra={"method": meth, "r": _clean(r), "p_value": _clean(pval), "n": n, "ci95": [_clean(ci[0]), _clean(ci[1])] if ci else None,
               "direction": direction, "strength": strength_label(r), "variables": [a, b], "alpha": 0.05, "significant": pval < 0.05},
    )
    run.step("result", f"r = {r:.3f} (n = {n})", {"r": _clean(r), "p_value": _clean(pval)}, n, 1)
    if n < 30:
        run.limitations.append(f"Only {n} complete pairs: the estimate is imprecise (see the confidence interval).")
    for name in (a, b):
        if re.search(r"(^|[^a-z])(id|ids|index|key|uuid|guid)([^a-z]|$)", name.lower()) or name.lower().endswith(("id", "_no", "number")):
            run.limitations.append(f"'{name}' looks like an identifier. Correlating an identifier with another column is usually not meaningful; check that this is the comparison you intended.")
    run.limitations.append("Association only — this analysis cannot show that either variable causes the other.")
    return Computation(result=result, steps=run.steps, accounting=run.accounting(n), method=method,
                       columns_used=run.columns_used(cols), limitations=run.limitations)



ALPHA = 0.05
EFFECT_THRESHOLD = 0.2  # Cohen: |d| >= 0.2 is at least a "small" effect
MIN_COMPARE_ROWS = 5
MAX_CATEGORY_LEVELS_COMPARE = 20
MIN_LEVEL_COUNT = 10
COMPARE_TABLE_ROWS = 10


def holm_adjust(pvals: list[float]) -> list[float]:
    """Holm-Bonferroni adjusted p-values (monotone), in the input order."""
    m = len(pvals)
    order = sorted(range(m), key=lambda i: pvals[i])
    adj = [0.0] * m
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * pvals[i]))
        adj[i] = running
    return adj


def welch(a: np.ndarray, b: np.ndarray) -> tuple[float, float, float] | None:
    """(cohen_d, p_value, mean_difference) for two samples, or None if undefined."""
    n1, n2 = len(a), len(b)
    if n1 < 3 or n2 < 3:
        return None
    v1, v2 = float(a.var(ddof=1)), float(b.var(ddof=1))
    if v1 == 0 and v2 == 0:
        return None
    sp = math.sqrt(((n1 - 1) * v1 + (n2 - 1) * v2) / (n1 + n2 - 2))
    se = math.sqrt(v1 / n1 + v2 / n2)
    if sp == 0 or se == 0:
        return None
    diff = float(a.mean() - b.mean())
    df = (v1 / n1 + v2 / n2) ** 2 / ((v1 / n1) ** 2 / (n1 - 1) + (v2 / n2) ** 2 / (n2 - 1))
    p = float(2 * sps.t.sf(abs(diff / se), df))
    return diff / sp, p, diff


def two_proportions(k1: int, n1: int, k2: int, n2: int) -> tuple[float, float] | None:
    """(cohen_h, p_value) for the difference between two proportions (pooled z-test)."""
    if n1 < 3 or n2 < 3:
        return None
    p1, p2, pooled = k1 / n1, k2 / n2, (k1 + k2) / (n1 + n2)
    se = math.sqrt(pooled * (1 - pooled) * (1 / n1 + 1 / n2))
    if se == 0:
        return None
    z = (p1 - p2) / se
    return 2 * math.asin(math.sqrt(p1)) - 2 * math.asin(math.sqrt(p2)), float(2 * sps.norm.sf(abs(z)))


def _is_identifier_name(name: str) -> bool:
    from app.readiness.infer import ID_TOKENS, name_tokens

    return bool(name_tokens(name) & ID_TOKENS)


def _run_compare(run: "_Run") -> Computation:
    p = run.plan
    gcol, gval, metric = p.group_by, (p.group_value or "").strip(), p.metric
    assert gcol and gval and metric
    method = Method(
        name=f"how {gval} differs from the other {gcol} groups",
        formula="numeric: Welch t-test and Cohen's d (pooled SD); categories: two-proportion z-test and Cohen's h; p-values Holm-adjusted across every factor tested",
        assumptions=["Differences between groups are associations; they do not show that a factor causes the result.",
                     "Observations are treated as independent.", f"'Notable' means adjusted p < {ALPHA} and |effect size| ≥ {EFFECT_THRESHOLD}."],
        policies={**POLICIES, "compared_factors": f"Every other column except '{metric}' and identifier-like columns; categories with ≥ {MIN_LEVEL_COUNT} rows."},
    )
    frame = run.apply_filters()
    labels = _group_labels(frame[gcol], run.types[gcol])
    gone = labels.isna()
    run.exclude("missing_group", int(gone.sum()))
    run.step("transform", f"Exclude rows where {gcol} is missing", {"policy": "missing_values"}, len(frame), int((~gone).sum()), [gcol])
    frame, labels = frame[~gone], labels[~gone]
    inn, out = labels == gval, labels != gval
    n_in, n_out = int(inn.sum()), int(out.sum())
    used = len(frame)
    cols = [gcol, metric]
    if n_in < MIN_COMPARE_ROWS or n_out < MIN_COMPARE_ROWS:
        return _insufficient(run, f"'{gval}' has {n_in} row(s) and the other groups {n_out}; at least {MIN_COMPARE_ROWS} on each side are needed to compare.", method, cols + [f.column for f in p.filters], used)
    run.step("transform", f"Split rows into '{gval}' ({n_in:,}) and all other {gcol} groups ({n_out:,})", {"in_group": n_in, "elsewhere": n_out}, used, used, [gcol])

    tests: list[dict[str, Any]] = []
    for name in frame.columns:
        if name in (gcol, metric) or _is_identifier_name(str(name)):
            continue
        t = run.types[name]
        col = frame[name]
        if t is ColumnType.NUMERIC:
            x = numeric_series(col)
            a, b = x[inn].dropna().to_numpy(), x[out].dropna().to_numpy()
            r = welch(a, b)
            if r is not None:
                tests.append({"factor": str(name), "kind": "number", "effect": r[0], "p": r[1], "difference": r[2], "in": float(a.mean()), "out": float(b.mean()), "n_in": len(a), "n_out": len(b)})
        elif t in (ColumnType.CATEGORICAL, ColumnType.BOOLEAN):
            lab = _group_labels(col, t)
            ok_in, ok_out = lab[inn].dropna(), lab[out].dropna()
            levels = lab.dropna().unique()
            if len(levels) > MAX_CATEGORY_LEVELS_COMPARE or len(ok_in) < 3 or len(ok_out) < 3:
                continue
            for lv in sorted(levels):
                k1, k2 = int((ok_in == lv).sum()), int((ok_out == lv).sum())
                if k1 + k2 < MIN_LEVEL_COUNT:
                    continue
                r2 = two_proportions(k1, len(ok_in), k2, len(ok_out))
                if r2 is not None:
                    s1, s2 = 100.0 * k1 / len(ok_in), 100.0 * k2 / len(ok_out)
                    tests.append({"factor": f"{name} = {lv}", "kind": "share %", "effect": r2[0], "p": r2[1], "difference": s1 - s2, "in": s1, "out": s2, "n_in": len(ok_in), "n_out": len(ok_out)})
    if not tests:
        return _insufficient(run, "There are no other numeric or low-cardinality category columns with enough variation to compare.", method, cols + [f.column for f in p.filters], used)
    adj = holm_adjust([t["p"] for t in tests])
    for t, a in zip(tests, adj):
        t["p_adj"] = a
        t["notable"] = bool(a < ALPHA and abs(t["effect"]) >= EFFECT_THRESHOLD)
    tests.sort(key=lambda t: (not t["notable"], -abs(t["effect"]), t["factor"]))
    run.step("calculation", f"Compare {len(tests)} factor(s) between '{gval}' and the rest; Holm-adjust p-values", {"tested": len(tests)}, used, len(tests), cols)
    shown = tests[:COMPARE_TABLE_ROWS]
    names = ["factor", "effect_size", "difference", "in_group", "elsewhere", "p_adjusted", "kind", "n_in_group", "n_elsewhere"]
    rows = [[t["factor"], _clean(t["effect"]), _clean(t["difference"]), _clean(t["in"]), _clean(t["out"]), _clean(t["p_adj"]), t["kind"], t["n_in"], t["n_out"]] for t in shown]
    notable = [t for t in tests if t["notable"]]
    findings = [{"factor": t["factor"], "direction": "higher" if t["difference"] > 0 else "lower", "effect": _clean(t["effect"]), "difference": _clean(t["difference"]),
                 "in_group": _clean(t["in"]), "elsewhere": _clean(t["out"]), "kind": t["kind"]} for t in notable[:5]]
    top = shown[0]
    result = Result(
        kind="table",
        headline=Headline(label=f"Largest difference: {top['factor']} (effect size)", value=_clean(top["effect"]), display=f"{top['effect']:+.2f}"),
        table=Table(columns=names, rows=rows, truncated=len(tests) > len(shown)),
        chart=_bar([r[0] for r in rows], [r[1] for r in rows], "factor", "effect size (Cohen's d / h)"),
        extra={"group": gval, "group_by": gcol, "metric": metric, "tested": len(tests), "notable": len(notable), "findings": findings, "alpha": ALPHA,
               "effect_threshold": EFFECT_THRESHOLD, "n_in_group": n_in, "n_elsewhere": n_out},
    )
    run.step("result", f"{len(notable)} of {len(tests)} factor(s) differ notably", {"notable": len(notable)}, len(tests), len(shown))
    run.limitations.append("Differences between groups are associations in this data; they do not establish that any factor causes the result.")
    if len(tests) > len(shown):
        run.limitations.append(f"Showing the {len(shown)} largest of {len(tests)} factors tested; p-values are adjusted for all {len(tests)}.")
    return Computation(result=result, steps=run.steps, accounting=run.accounting(used), method=method,
                       columns_used=run.columns_used(cols + [str(t["factor"]).split(" = ")[0] for t in shown] + [f.column for f in p.filters]), limitations=run.limitations)

_DISPATCH = {
    Operation.DATASET_INFO: _run_info,
    Operation.AGGREGATE: _run_aggregate,
    Operation.GROUP_AGGREGATE: _run_group,
    Operation.MISSING_VALUES: _run_missing,
    Operation.DUPLICATES: _run_duplicates,
    Operation.DISTRIBUTION: _run_distribution,
    Operation.TIME_AGGREGATE: _run_time,
    Operation.CORRELATION: _run_correlation,
    Operation.COMPARE_GROUP: _run_compare,
}


def execute_plan(df: pd.DataFrame, plan: QueryPlan, types: dict[str, ColumnType], *, fingerprint: str = "") -> Computation:
    """Run an already-validated plan. Raises only for programming errors, never for bad data."""
    run = _Run(df, plan, types)
    run.after_filters = len(df)
    run.step("dataset", f"Load dataset ({len(df):,} rows, {len(df.columns)} columns)",
             {"rows": len(df), "columns": len(df.columns), "fingerprint": fingerprint}, None, len(df))
    comp = _DISPATCH[plan.operation](run)
    return comp
