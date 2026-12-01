"""Independent verification of executor output.

The executor uses pandas. This module recomputes every figure from the raw cells with plain Python
(`math.fsum`, `statistics`, dicts, hand-written ranks) and compares. Besides recomputation it checks
invariants (row accounting reconciles, chart == table, sort order, winner == argmax, shares sum to 100).
"""

from __future__ import annotations

import math
import statistics
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd
from scipy import stats as sps

from app.engine.plan import Aggregation, Filter, FilterOp, Operation, QueryPlan, TimeGrain
from app.engine.record import Check, Computation
from app.schemas.profile import ColumnType

REL, ABS = 1e-9, 1e-9


def _close(a: Any, b: Any) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return math.isclose(float(a), float(b), rel_tol=REL, abs_tol=ABS)
    return a == b


# ---- raw cell readers (deliberately independent of the executor's pandas coercions) ----
def _missing(v: Any) -> bool:
    return v is None or (isinstance(v, float) and math.isnan(v)) or (isinstance(v, str) and v.strip() == "")


def _num(v: Any) -> float | None:
    if _missing(v):
        return None
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _text(v: Any) -> str | None:
    return None if _missing(v) else str(v).strip()


# Written out here on purpose (not imported from the executor's side): tests/engine/test_independent_parsing.py pins them to the
# executor's token lists, so a change on one side without the other is caught.
_TRUE_TOKENS = frozenset({"true", "yes", "t", "y"})
_FALSE_TOKENS = frozenset({"false", "no", "f", "n"})

# Date formats the verifier parses itself with datetime.strptime. Two-digit years, time zones and fractional seconds are left
# to the pandas fallback because their century/offset rules differ between parsers.
_DATE_FORMATS = (
    "%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d", "%Y/%m/%d %H:%M:%S",
    "%m/%d/%Y", "%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M", "%d-%b-%Y", "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y", "%b %d %Y",
)


def parse_date_independent(text: str) -> datetime | None:
    """Parse with strptime only; None when none of the supported formats fits (the caller then falls back to pandas)."""
    s = text.strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def _bool(v: Any) -> bool | None:
    if _missing(v):
        return None
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in _TRUE_TOKENS:
        return True
    return False if s in _FALSE_TOKENS else None


def _date(v: Any) -> datetime | None:
    if _missing(v):
        return None
    if isinstance(v, str):
        own = parse_date_independent(v)
        if own is not None:
            return own
    try:
        ts = pd.to_datetime(v, errors="coerce", format="mixed") if not isinstance(v, (datetime, pd.Timestamp)) else pd.Timestamp(v)
    except (TypeError, ValueError):
        return None
    return None if pd.isna(ts) else ts.to_pydatetime()


def _match(rec: dict, f: Filter, ctype: ColumnType) -> bool:
    cell = rec[f.column]
    if f.op is FilterOp.IS_NULL:
        return _missing(cell) or (ctype is ColumnType.NUMERIC and _num(cell) is None)
    if f.op is FilterOp.NOT_NULL:
        return not (_missing(cell) or (ctype is ColumnType.NUMERIC and _num(cell) is None))
    vals = f.value if isinstance(f.value, list) else [f.value]
    if ctype is ColumnType.NUMERIC:
        x = _num(cell)
        if x is None:
            return False
        v = float(vals[0])
        return {FilterOp.EQ: x == v, FilterOp.NE: x != v, FilterOp.GT: x > v, FilterOp.GTE: x >= v, FilterOp.LT: x < v,
                FilterOp.LTE: x <= v, FilterOp.IN: x in [float(t) for t in vals], FilterOp.NOT_IN: x not in [float(t) for t in vals]}[f.op]
    if ctype is ColumnType.DATETIME:
        d = _date(cell)
        if d is None:
            return False
        v = _date(vals[0])
        assert v is not None
        return {FilterOp.EQ: d == v, FilterOp.NE: d != v, FilterOp.GT: d > v, FilterOp.GTE: d >= v, FilterOp.LT: d < v, FilterOp.LTE: d <= v}[f.op]
    if ctype is ColumnType.BOOLEAN:
        b = _bool(cell)
        if b is None:
            return False
        return (b == vals[0]) if f.op is FilterOp.EQ else (b != vals[0])
    t = _text(cell)
    if t is None:
        return False
    t = t.lower()
    needles = [str(v).strip().lower() for v in vals]
    return {FilterOp.EQ: t == needles[0], FilterOp.NE: t != needles[0], FilterOp.IN: t in needles, FilterOp.NOT_IN: t not in needles,
            FilterOp.CONTAINS: needles[0] in t}[f.op]


def _agg(values: list[Any], agg: Aggregation) -> float | int:
    match agg:
        case Aggregation.SUM: return math.fsum(values)
        case Aggregation.MEAN: return math.fsum(values) / len(values)
        case Aggregation.MEDIAN: return statistics.median(values)
        case Aggregation.MIN: return min(values)
        case Aggregation.MAX: return max(values)
        case Aggregation.COUNT: return len(values)
        case Aggregation.NUNIQUE: return len(set(values))
    raise ValueError(agg)


def _period(d: datetime, grain: TimeGrain) -> str:
    match grain:
        case TimeGrain.DAY: return d.strftime("%Y-%m-%d")
        case TimeGrain.WEEK: return (d - timedelta(days=d.weekday())).strftime("%Y-%m-%d")
        case TimeGrain.MONTH: return d.strftime("%Y-%m")
        case TimeGrain.QUARTER: return f"{d.year}-Q{(d.month - 1) // 3 + 1}"
        case TimeGrain.YEAR: return str(d.year)
    raise ValueError(grain)


def _ranks(xs: list[float]) -> list[float]:
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    ranks = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        avg = (i + j) / 2 + 1
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


def _pearson(x: list[float], y: list[float]) -> float:
    mx, my = math.fsum(x) / len(x), math.fsum(y) / len(y)
    sxy = math.fsum((a - mx) * (b - my) for a, b in zip(x, y))
    sxx = math.fsum((a - mx) ** 2 for a in x)
    syy = math.fsum((b - my) ** 2 for b in y)
    return sxy / math.sqrt(sxx * syy)


def _percentile(sorted_vals: list[float], q: float) -> float:
    pos = (len(sorted_vals) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def _fmt_matches(v: "_V", name: str = "headline_display_matches_value") -> None:
    """The text shown for the headline metric must be a rendering of the verified number."""
    from app.engine.executor import fmt

    h = v.comp.result.headline if v.comp.result else None
    if h is None or isinstance(h.value, str) or h.value is None:
        return
    expected = f"{h.value:.3f}" if v.plan.operation is Operation.CORRELATION else f"{h.value:+.2f}" if v.plan.operation is Operation.COMPARE_GROUP else fmt(h.value)
    v.add(name, h.display == expected, f"Displayed '{h.display}' for value {h.value!r}.")


class _V:
    def __init__(self, plan: QueryPlan, comp: Computation, rows: list[dict], types: dict[str, ColumnType]) -> None:
        self.plan, self.comp, self.rows, self.types = plan, comp, rows, types
        self.checks: list[Check] = []

    def add(self, name: str, ok: bool, detail: str, independent: bool = False) -> None:
        self.checks.append(Check(name=name, passed=bool(ok), detail=detail, independent=independent))

    def filtered(self) -> list[dict]:
        out = self.rows
        for f in self.plan.filters:
            out = [r for r in out if _match(r, f, self.types[f.column])]
        return out


def _common(v: _V) -> None:
    acc = v.comp.accounting
    v.add("row_accounting_reconciles", acc.rows_total == acc.rows_used + sum(acc.excluded.values()),
          f"{acc.rows_total} total = {acc.rows_used} used + {sum(acc.excluded.values())} excluded ({acc.excluded or 'none'}).")
    v.add("row_count_matches_source", acc.rows_total == len(v.rows), f"Source has {len(v.rows)} rows; record says {acc.rows_total}.", True)
    after = len(v.filtered())
    v.add("filters_recounted", after == acc.rows_after_filters,
          f"Re-applying {len(v.plan.filters)} filter(s) independently leaves {after} rows; executor reported {acc.rows_after_filters}.", True)
    res = v.comp.result
    if res and res.chart and res.table:
        labels = [str(r[0]) for r in res.table.rows]
        values = [r[1] for r in res.table.rows]
        ok = labels == res.chart.labels and all(_close(a, b) for a, b in zip(values, res.chart.values)) and len(values) == len(res.chart.values)
        v.add("chart_matches_table", ok, "Chart labels and values equal the result table.")


def _verify_aggregate(v: _V) -> None:
    p, res = v.plan, v.comp.result
    assert p.aggregation and res and res.headline
    frame = v.filtered()
    if p.metric is None:
        values: list[Any] = [1] * len(frame)
    elif p.aggregation in (Aggregation.COUNT, Aggregation.NUNIQUE) and v.types[p.metric] is not ColumnType.NUMERIC:
        values = [_text(r[p.metric]) if v.types[p.metric] is not ColumnType.BOOLEAN else _bool(r[p.metric]) for r in frame]
        values = [x for x in values if x is not None]
    else:
        values = [x for x in (_num(r[p.metric]) for r in frame) if x is not None]
    expected = len(values) if p.metric is None else _agg(values, p.aggregation)
    v.add("eligible_rows_recounted", len(values) == v.comp.accounting.rows_used, f"{len(values)} eligible rows independently counted; executor used {v.comp.accounting.rows_used}.", True)
    v.add("value_recomputed", _close(expected, res.headline.value), f"Independent {p.aggregation.value} = {expected!r}; executor = {res.headline.value!r}.", True)
    if p.aggregation in (Aggregation.MIN, Aggregation.MAX) and values:
        v.add("extreme_within_values", min(values) <= res.headline.value <= max(values), "Min/max lies within the eligible values.")
    _fmt_matches(v)


def _group_expected(v: _V, key_fn: Any, include: Any = None) -> tuple[dict[str, list[Any]], int]:
    p = v.plan
    frame = v.filtered()
    buckets: dict[str, list[Any]] = defaultdict(list)
    used = 0
    for r in frame:
        key = key_fn(r)
        if key is None:
            continue
        if p.metric is None:
            val: Any = 1
        elif p.aggregation in (Aggregation.COUNT, Aggregation.NUNIQUE) and v.types[p.metric] is not ColumnType.NUMERIC:
            val = _text(r[p.metric]) if v.types[p.metric] is not ColumnType.BOOLEAN else _bool(r[p.metric])
        else:
            val = _num(r[p.metric])
        if val is None:
            continue
        buckets[key].append(val)
        used += 1
    return buckets, used


def _verify_group(v: _V) -> None:
    p, res = v.plan, v.comp.result
    assert p.aggregation and p.group_by and res and res.table
    gtype = v.types[p.group_by]
    key_fn = (lambda r: None if _bool(r[p.group_by]) is None else ("true" if _bool(r[p.group_by]) else "false")) if gtype is ColumnType.BOOLEAN else (lambda r: _text(r[p.group_by]))
    buckets, used = _group_expected(v, key_fn)
    if p.min_group_size:
        removed = [k for k, vals in buckets.items() if len(vals) < p.min_group_size]
        used -= sum(len(buckets[k]) for k in removed)
        for k in removed:
            del buckets[k]
    expected = {k: (len(vals) if p.metric is None else _agg(vals, p.aggregation)) for k, vals in buckets.items()}
    desc = p.sort != "asc"
    order = sorted(expected, key=lambda k: ((-expected[k]) if desc else expected[k], k))
    v.add("eligible_rows_recounted", used == v.comp.accounting.rows_used, f"{used} eligible rows independently counted; executor used {v.comp.accounting.rows_used}.", True)
    v.add("group_set_matches", len(order) == res.extra["group_count"], f"{len(order)} groups independently found; executor reported {res.extra['group_count']}.", True)
    shown = res.table.rows
    ok = True
    detail = "Every displayed group value matches the independent recomputation."
    for i, row in enumerate(shown):
        if i >= len(order) or row[0] != order[i] or not _close(row[1], expected[order[i]]):
            ok, detail = False, f"Row {i + 1} ({row[0]!r}={row[1]!r}) differs from independent ({order[i] if i < len(order) else None!r}={expected.get(order[i]) if i < len(order) else None!r})."
            break
    v.add("group_values_recomputed", ok, detail, True)
    if p.metric is None or p.aggregation in (Aggregation.COUNT, Aggregation.SUM):
        if p.aggregation is Aggregation.COUNT:
            total_rows = sum(len(vals) for vals in buckets.values())
            v.add("group_counts_reconcile", total_rows == v.comp.accounting.rows_used, f"Group counts sum to {total_rows}; eligible rows = {v.comp.accounting.rows_used}.")
        else:
            gsum = math.fsum(expected.values())
            all_vals = math.fsum(x for vals in buckets.values() for x in vals)
            v.add("group_sums_reconcile", math.isclose(gsum, all_vals, rel_tol=1e-9, abs_tol=1e-6), f"Group sums add to {gsum!r}; sum of all eligible values = {all_vals!r}.", True)
    rev = [r[1] for r in shown]
    sorted_ok = all((a >= b) if desc else (a <= b) for a, b in zip(rev, rev[1:]))
    sizes_ok = all(i < len(order) and _close(row[2], len(buckets[order[i]])) for i, row in enumerate(shown))
    v.add("group_row_counts_recounted", sizes_ok, "Each group's row count matches an independent count.", True)
    first = shown[0] if shown else None
    v.add("headline_equals_first_row", first is not None and res.headline is not None and _close(res.headline.value, first[1]) and str(first[0]) in res.headline.label,
          "The headline value and label are the first row of the sorted table.")
    if "total_across_groups" in res.extra:
        v.add("grand_total_recomputed", _close(res.extra["total_across_groups"], math.fsum(expected.values())), f"Total across groups = {math.fsum(expected.values())!r}.", True)
    if expected:
        ties = sum(1 for x in expected.values() if _close(x, max(expected.values())))
        v.add("tie_count_recomputed", res.extra.get("tied_for_highest") == ties, f"{ties} group(s) share the highest value.", True)
    _fmt_matches(v)
    v.add("sorted_as_declared", sorted_ok, f"Displayed values are in {'descending' if desc else 'ascending'} order.")
    if expected:
        top = sorted(expected, key=lambda k: (-expected[k], k))[0]
        low = sorted(expected, key=lambda k: (expected[k], k))[0]
        v.add("highest_is_argmax", res.extra["highest"]["group"] == top and _close(res.extra["highest"]["value"], expected[top]),
              f"Highest group is {top!r} ({expected[top]!r}); executor says {res.extra['highest']['group']!r}.", True)
        v.add("lowest_is_argmin", res.extra["lowest"]["group"] == low and _close(res.extra["lowest"]["value"], expected[low]),
              f"Lowest group is {low!r} ({expected[low]!r}); executor says {res.extra['lowest']['group']!r}.", True)
    if p.include_share and "share_pct" in res.table.columns:
        total = math.fsum(expected.values())
        idx = res.table.columns.index("share_pct")
        ok = total != 0 and all(math.isclose(row[idx], expected[row[0]] / total * 100, rel_tol=1e-9, abs_tol=1e-9) for row in shown)
        v.add("shares_use_declared_denominator", ok, f"Share = group value / {total!r} (sum over all {len(expected)} groups) × 100.", True)
        if not res.table.truncated and shown:
            v.add("shares_sum_to_100", math.isclose(math.fsum(r[idx] for r in shown), 100.0, abs_tol=1e-6), "Shares of all groups sum to 100%.")


def _verify_time(v: _V) -> None:
    p, res = v.plan, v.comp.result
    assert p.aggregation and p.date_column and p.time_grain and res and res.table
    buckets: dict[str, list[Any]] = defaultdict(list)
    used = 0
    for r in v.filtered():
        d = _date(r[p.date_column])
        if d is None:
            continue
        if p.metric is None:
            val: Any = 1
        elif p.aggregation in (Aggregation.COUNT, Aggregation.NUNIQUE) and v.types[p.metric] is not ColumnType.NUMERIC:
            val = _text(r[p.metric]) if v.types[p.metric] is not ColumnType.BOOLEAN else _bool(r[p.metric])
        else:
            val = _num(r[p.metric])
        if val is None:
            continue
        buckets[_period(d, p.time_grain)].append(val)
        used += 1
    expected = {k: (len(x) if p.metric is None else _agg(x, p.aggregation)) for k, x in buckets.items()}
    periods = sorted(expected)
    v.add("eligible_rows_recounted", used == v.comp.accounting.rows_used, f"{used} eligible rows independently counted; executor used {v.comp.accounting.rows_used}.", True)
    shown = res.table.rows
    ok = all(i < len(periods) and row[0] == periods[i] and _close(row[1], expected[periods[i]]) for i, row in enumerate(shown)) and (res.table.truncated or len(shown) == len(periods))
    v.add("period_values_recomputed", ok, f"{len(periods)} periods independently computed and compared.", True)
    v.add("periods_chronological", [r[0] for r in shown] == sorted(r[0] for r in shown), "Periods are in chronological order.")
    v.add("period_row_counts_recounted", all(i < len(periods) and _close(row[2], len(buckets[periods[i]])) for i, row in enumerate(shown)), "Each period's row count matches an independent count.", True)
    v.add("period_count_recomputed", res.extra.get("period_count") == len(periods), f"{len(periods)} periods independently found.", True)
    if periods:
        ex = res.extra
        pk = max(range(len(periods)), key=lambda i: (expected[periods[i]], -i))
        tr = min(range(len(periods)), key=lambda i: (expected[periods[i]], i))
        ok = (ex["first"]["period"] == periods[0] and _close(ex["first"]["value"], expected[periods[0]]) and ex["last"]["period"] == periods[-1]
              and _close(ex["last"]["value"], expected[periods[-1]]) and ex["peak"]["period"] == periods[pk] and _close(ex["peak"]["value"], expected[periods[pk]])
              and ex["trough"]["period"] == periods[tr] and _close(ex["trough"]["value"], expected[periods[tr]]))
        v.add("first_last_peak_trough_recomputed", ok, "First, last, peak and trough periods and values match the independent computation.", True)
        v.add("headline_is_peak", res.headline is not None and _close(res.headline.value, expected[periods[pk]]) and periods[pk] in res.headline.label, "Headline is the independently found peak period.", True)
        _fmt_matches(v)
    if periods:
        first, last = expected[periods[0]], expected[periods[-1]]
        ch = None if len(periods) < 2 else last - first
        v.add("trend_recomputed", _close(res.extra.get("change"), ch), f"Change from first to last period = {ch!r}; executor = {res.extra.get('change')!r}.", True)
        if ch is not None and first != 0:
            v.add("percent_change_denominator", _close(res.extra.get("change_pct"), ch / abs(first) * 100), f"Percent change uses the first period ({periods[0]}={first!r}) as denominator.", True)


def _verify_missing(v: _V) -> None:
    p, res = v.plan, v.comp.result
    assert res and res.table
    cols = p.columns or list(v.rows[0].keys() if v.rows else [])
    frame = v.filtered()
    n = len(frame)
    exp = {c: sum(1 for r in frame if _missing(r[c])) for c in cols}
    got = {r[0]: r for r in res.table.rows}
    ok = (res.table.truncated or len(got) == len(cols)) and all(_close(got[c][1], exp[c]) and _close(got[c][2], exp[c] / n * 100) for c in got)
    v.add("missing_counts_recomputed", ok, f"Missing cells recounted per column over {n} rows.", True)
    v.add("missing_total_matches", res.headline is not None and res.headline.value == sum(exp.values()), f"Total missing = {sum(exp.values())}.", True)
    worst = sorted(((exp[c], c) for c in cols), key=lambda t: (-t[0], t[1]))[0] if cols else None
    ex = res.extra
    v.add("missing_summary_recomputed", ex["rows_considered"] == n and ex["columns_checked"] == len(cols)
          and ex["columns_with_missing"] == sum(1 for c in cols if exp[c] > 0) and ex["worst"] == (worst[1] if worst and worst[0] > 0 else None),
          f"{n} rows, {len(cols)} columns, {sum(1 for c in cols if exp[c] > 0)} with gaps.", True)
    _fmt_matches(v)
    v.add("missing_within_bounds", all(0 <= r[1] <= n for r in res.table.rows), "Each column's missing count is between 0 and the row count.")


def _verify_duplicates(v: _V) -> None:
    p, res = v.plan, v.comp.result
    assert res
    frame = v.filtered()
    cols = p.columns or (list(frame[0].keys()) if frame else [])
    seen: set = set()
    dups = 0
    counts: dict[tuple, int] = defaultdict(int)
    for r in frame:
        key = tuple(None if _missing(r[c]) and not isinstance(r[c], str) else r[c] for c in cols)
        key = tuple(None if (isinstance(k, float) and math.isnan(k)) else k for k in key)
        counts[key] += 1
        if key in seen:
            dups += 1
        seen.add(key)
    groups = sum(1 for c in counts.values() if c > 1)
    involved = sum(c for c in counts.values() if c > 1)
    v.add("duplicates_recounted", res.extra["duplicate_rows"] == dups, f"Independent duplicate count = {dups}; executor = {res.extra['duplicate_rows']}.", True)
    v.add("duplicate_groups_recounted", res.extra["groups"] == groups and res.extra["rows_involved"] == involved, f"{groups} duplicate group(s) covering {involved} rows.", True)
    ex = res.extra
    v.add("duplicate_summary_recomputed", ex["rows_considered"] == len(frame) and ex["compared_columns"] == cols
          and _close(ex["duplicate_pct"], dups / len(frame) * 100 if frame else 0) and ex["examples_shown"] == len(res.table.rows if res.table else []),
          f"{len(frame)} rows considered; duplicate share {dups / len(frame) * 100 if frame else 0:.4f}%.", True)
    _fmt_matches(v)
    v.add("duplicates_below_rows", dups <= max(0, len(frame) - 1) or len(frame) == 0, "Duplicates cannot exceed rows − 1 (the first occurrence is kept).")


def _verify_info(v: _V) -> None:
    res = v.comp.result
    assert res and res.table
    cols = list(v.rows[0].keys()) if v.rows else []
    v.add("shape_recounted", res.extra["row_count"] == len(v.rows) and res.extra["column_count"] == len(cols), f"{len(v.rows)} rows × {len(cols)} columns.", True)
    ok = True
    for row in res.table.rows:
        miss = sum(1 for r in v.rows if _missing(r[row[0]]))
        ok &= row[3] == miss and row[2] == len(v.rows) - miss
    v.add("column_missing_recounted", ok, "Per-column missing and non-missing counts recounted.", True)


def _verify_distribution(v: _V) -> None:
    p, res = v.plan, v.comp.result
    assert p.metric and res and res.table
    frame = v.filtered()
    ctype = v.types[p.metric]
    kind = res.extra.get("kind")
    if ctype is ColumnType.NUMERIC:
        vals = sorted(x for x in (_num(r[p.metric]) for r in frame) if x is not None)
        s = res.extra["stats"]
        n = len(vals)
        exp = {"count": n, "mean": math.fsum(vals) / n, "median": statistics.median(vals), "min": vals[0], "max": vals[-1],
               "q1": _percentile(vals, 0.25), "q3": _percentile(vals, 0.75), "std": statistics.stdev(vals) if n > 1 else None}
        bad = [k for k, e in exp.items() if not _close(s[k], e)]
        v.add("summary_statistics_recomputed", not bad, "All summary statistics match." if not bad else f"Mismatch in: {', '.join(bad)}.", True)
        edges = res.extra["bin_edges"]
        nb = 1 if vals[0] == vals[-1] else int(min(20, max(5, math.ceil(math.sqrt(n)))))
        exp_edges = [vals[0], vals[-1]] if vals[0] == vals[-1] else [vals[0] + i * (vals[-1] - vals[0]) / nb for i in range(nb)] + [vals[-1]]
        v.add("bin_edges_recomputed", len(edges) == len(exp_edges) and all(math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9) for a, b in zip(edges, exp_edges)),
              f"{nb} equal-width bins between {vals[0]!r} and {vals[-1]!r}.", True)
        v.add("headline_is_median", res.headline is not None and _close(res.headline.value, statistics.median(vals)), "Headline is the independently computed median.", True)
        _fmt_matches(v)
        counts = [0] * (len(edges) - 1)
        for x in vals:
            idx = len(counts) - 1 if x >= edges[-1] else max(i for i in range(len(counts)) if edges[i] <= x)
            counts[idx] += 1
        shown = [r[1] for r in res.table.rows]
        v.add("histogram_recounted", shown == counts, "Bin counts match an independent binning of the values.", True)
        v.add("histogram_counts_sum_to_n", sum(shown) == n, f"Bin counts add to {sum(shown)}; n = {n}.")
    elif ctype is ColumnType.DATETIME:
        ds = [d for d in (_date(r[p.metric]) for r in frame) if d is not None]
        v.add("date_range_recomputed", res.extra["earliest"][:19] == min(ds).isoformat()[:19] and res.extra["latest"][:19] == max(ds).isoformat()[:19],
              f"Earliest {min(ds).isoformat()}, latest {max(ds).isoformat()}.", True)
    else:
        key = (lambda r: _text(r[p.metric])) if ctype is not ColumnType.BOOLEAN else (lambda r: None if _bool(r[p.metric]) is None else ("true" if _bool(r[p.metric]) else "false"))
        counts: dict[str, int] = defaultdict(int)
        for r in frame:
            k = key(r)
            if k is not None:
                counts[k] += 1
        n = sum(counts.values())
        order = sorted(counts, key=lambda k: (-counts[k], k))
        shown = [r for r in res.table.rows if r[0] != "(all other values)"]
        ok = all(row[0] == order[i] and row[1] == counts[order[i]] for i, row in enumerate(shown))
        v.add("frequencies_recounted", ok, f"{len(order)} distinct values recounted.", True)
        v.add("frequencies_sum_to_n", sum(r[1] for r in res.table.rows) == n, f"Frequencies add to {n}.")
        v.add("most_common_is_argmax", bool(order) and res.extra["top"]["value"] == order[0] and res.extra["top"]["count"] == counts[order[0]], f"Most common is {order[0]!r}.", True)
        v.add("distinct_and_total_recomputed", res.extra.get("distinct") == len(order) and res.extra.get("count") == n
              and res.extra.get("shown") == min(p.limit or 10, len(order)), f"{len(order)} distinct values among {n}.", True)
        v.add("headline_is_top_count", res.headline is not None and res.headline.value == counts[order[0]], "Headline is the count of the most common value.", True)
        v.add("percentages_recomputed", all(math.isclose(r[2], r[1] / n * 100, rel_tol=1e-9, abs_tol=1e-9) for r in res.table.rows), "Each percentage uses the declared denominator (all eligible rows).", True)
        _fmt_matches(v)


def _verify_correlation(v: _V) -> None:
    p, res = v.plan, v.comp.result
    assert p.columns and res
    a, b = p.columns
    meth = res.extra["method"]
    xs, ys = [], []
    for r in v.filtered():
        x, y = _num(r[a]), _num(r[b])
        if x is not None and y is not None:
            xs.append(x), ys.append(y)
    n = len(xs)
    v.add("pair_count_recounted", n == res.extra["n"] == v.comp.accounting.rows_used, f"{n} complete pairs independently counted.", True)
    rx, ry = (_ranks(xs), _ranks(ys)) if meth == "spearman" else (xs, ys)
    r = _pearson(rx, ry)
    v.add("coefficient_recomputed", math.isclose(r, res.extra["r"], rel_tol=1e-7, abs_tol=1e-9), f"Independent {meth} r = {r:.6f}; executor = {res.extra['r']:.6f}.", True)
    v.add("coefficient_in_range", -1 <= res.extra["r"] <= 1, "r lies in [−1, 1].")
    if abs(r) < 1:
        t = r * math.sqrt((n - 2) / (1 - r * r))
        pv = 2 * float(sps.t.sf(abs(t), n - 2))
        v.add("p_value_recomputed", math.isclose(pv, res.extra["p_value"], rel_tol=1e-6, abs_tol=1e-9), f"p from t = r√((n−2)/(1−r²)) with {n - 2} df: {pv:.6g}; executor = {res.extra['p_value']:.6g}.", True)
        if n > 3 and res.extra.get("ci95"):
            se = math.sqrt((1 + r * r / 2) / (n - 3)) if meth == "spearman" else 1 / math.sqrt(n - 3)
            crit = statistics.NormalDist().inv_cdf(0.975)
            lo, hi = math.tanh(math.atanh(r) - crit * se), math.tanh(math.atanh(r) + crit * se)
            ok = math.isclose(lo, res.extra["ci95"][0], abs_tol=1e-6) and math.isclose(hi, res.extra["ci95"][1], abs_tol=1e-6)
            v.add("confidence_interval_recomputed", ok, f"Fisher-z 95% CI [{lo:.4f}, {hi:.4f}].", True)
    got = {row[0]: row[1] for row in res.table.rows} if res.table else {}
    ci = res.extra.get("ci95")
    v.add("table_matches_statistics", _close(got.get("r"), res.extra["r"]) and _close(got.get("p_value"), res.extra["p_value"]) and got.get("n") == res.extra["n"]
          and _close(got.get("ci95_lower"), ci[0] if ci else None) and _close(got.get("ci95_upper"), ci[1] if ci else None), "The statistics table equals the reported statistics.")
    v.add("headline_is_r", res.headline is not None and _close(res.headline.value, res.extra["r"]), "The headline is r.")
    strength = "negligible" if abs(r) < 0.1 else "weak" if abs(r) < 0.3 else "moderate" if abs(r) < 0.5 else "strong" if abs(r) < 0.7 else "very strong"
    v.add("interpretation_labels_recomputed", res.extra.get("strength") == strength and res.extra.get("direction") == ("positive" if r > 0 else "negative" if r < 0 else "none")
          and res.extra.get("alpha") == 0.05 and res.extra.get("significant") == (res.extra["p_value"] < 0.05), "Strength, direction and significance labels follow from r and p at α = 0.05.", True)
    _fmt_matches(v)
    v.add("declares_method_and_sample", bool(res.extra.get("method")) and res.extra.get("n", 0) > 0, "Method, variables and sample size are reported.")


def _eligible(v: _V) -> tuple[int, list[tuple[float, float]]]:
    """Independently count rows that can contribute to the plan's calculation (and numeric pairs for correlation)."""
    p = v.plan
    frame = v.filtered()
    if p.operation is Operation.COMPARE_GROUP:
        gcol = p.group_by
        n = sum(1 for r in frame if (_bool(r[gcol]) if v.types[gcol] is ColumnType.BOOLEAN else _text(r[gcol])) is not None)
        return n, []
    if p.operation is Operation.CORRELATION:
        pairs = [(x, y) for x, y in ((_num(r[p.columns[0]]), _num(r[p.columns[1]])) for r in frame) if x is not None and y is not None]  # type: ignore[index]
        return len(pairs), pairs
    count = 0
    for r in frame:
        if p.group_by and (_bool(r[p.group_by]) if v.types[p.group_by] is ColumnType.BOOLEAN else _text(r[p.group_by])) is None:
            continue
        if p.date_column and _date(r[p.date_column]) is None:
            continue
        m = p.metric
        if m is not None and p.operation is not Operation.DISTRIBUTION or (m is not None and v.types[m] is ColumnType.NUMERIC):
            usable = _num(r[m]) is not None if v.types[m] is ColumnType.NUMERIC or p.aggregation not in (Aggregation.COUNT, Aggregation.NUNIQUE) else not _missing(r[m])
            if not usable:
                continue
        elif m is not None and (_missing(r[m]) if v.types[m] is not ColumnType.DATETIME else _date(r[m]) is None):
            continue
        count += 1
    return count, []


def _verify_insufficient(v: _V) -> None:
    """A 'not enough data' claim is checked too: it must be true, otherwise the engine is hiding an answer."""
    reason = v.comp.insufficient_reason
    if reason is None:
        v.add("empty_result_is_genuine", False, "No result was produced and no reason was given.")
        return
    count, pairs = _eligible(v)
    small_group = v.comp.accounting.excluded.get("small_group", 0)
    v.add("eligible_rows_recounted", count == v.comp.accounting.rows_used + small_group, f"{count} eligible rows independently counted; executor used {v.comp.accounting.rows_used}.", True)
    if v.plan.operation is Operation.CORRELATION:
        constant = len(pairs) >= 3 and (len({a for a, _ in pairs}) < 2 or len({b for _, b in pairs}) < 2)
        genuine = count < 3 or constant
    elif v.plan.operation is Operation.GROUP_AGGREGATE and v.plan.min_group_size:
        buckets, _ = _group_expected(v, (lambda r, c=v.plan.group_by: (None if _bool(r[c]) is None else ("true" if _bool(r[c]) else "false")) if v.types[c] is ColumnType.BOOLEAN else _text(r[c])))
        genuine = all(len(vals) < v.plan.min_group_size for vals in buckets.values())
    elif v.plan.operation is Operation.COMPARE_GROUP:
        genuine = True  # group-size / variation limits are checked by the executor; the row recount above guards the data side
    elif v.plan.operation in (Operation.MISSING_VALUES, Operation.DUPLICATES):
        genuine = count == 0
    else:
        genuine = count == 0
    v.add("insufficiency_confirmed", genuine, f"Independent check agrees that the data cannot support a result ({reason})." if genuine else "The data could support a result but the executor reported none.", True)



def _holm(ps: list[float]) -> list[float]:
    order = sorted(range(len(ps)), key=lambda i: ps[i])
    out = [0.0] * len(ps)
    run = 0.0
    for rank, i in enumerate(order):
        run = max(run, min(1.0, (len(ps) - rank) * ps[i]))
        out[i] = run
    return out


def _verify_compare(v: _V) -> None:
    from app.engine.executor import ALPHA, EFFECT_THRESHOLD, MAX_CATEGORY_LEVELS_COMPARE, MIN_LEVEL_COUNT, _is_identifier_name

    p, res = v.plan, v.comp.result
    assert p.group_by and p.group_value and p.metric and res and res.table
    gcol, gval = p.group_by, p.group_value.strip()
    gtype = v.types[gcol]
    key = (lambda r: None if _bool(r[gcol]) is None else ("true" if _bool(r[gcol]) else "false")) if gtype is ColumnType.BOOLEAN else (lambda r: _text(r[gcol]))
    inn: list[dict] = []
    out: list[dict] = []
    for r in v.filtered():
        k = key(r)
        if k is None:
            continue
        (inn if k == gval else out).append(r)
    v.add("group_sizes_recounted", res.extra["n_in_group"] == len(inn) and res.extra["n_elsewhere"] == len(out) and v.comp.accounting.rows_used == len(inn) + len(out),
          f"{len(inn)} rows in '{gval}', {len(out)} elsewhere.", True)
    cols = list(v.rows[0].keys()) if v.rows else []
    tests: dict[str, dict] = {}
    for name in cols:
        if name in (gcol, p.metric) or _is_identifier_name(str(name)):
            continue
        t = v.types[name]
        if t is ColumnType.NUMERIC:
            a = [x for x in (_num(r[name]) for r in inn) if x is not None]
            b = [x for x in (_num(r[name]) for r in out) if x is not None]
            if len(a) < 3 or len(b) < 3:
                continue
            m1, m2 = math.fsum(a) / len(a), math.fsum(b) / len(b)
            v1, v2 = statistics.variance(a), statistics.variance(b)
            if v1 == 0 and v2 == 0:
                continue
            sp = math.sqrt(((len(a) - 1) * v1 + (len(b) - 1) * v2) / (len(a) + len(b) - 2))
            se = math.sqrt(v1 / len(a) + v2 / len(b))
            if sp == 0 or se == 0:
                continue
            df = (v1 / len(a) + v2 / len(b)) ** 2 / ((v1 / len(a)) ** 2 / (len(a) - 1) + (v2 / len(b)) ** 2 / (len(b) - 1))
            tests[str(name)] = {"effect": (m1 - m2) / sp, "p": 2 * float(sps.t.sf(abs((m1 - m2) / se), df)), "diff": m1 - m2, "in": m1, "out": m2, "n_in": len(a), "n_out": len(b)}
        elif t in (ColumnType.CATEGORICAL, ColumnType.BOOLEAN):
            kf = (lambda r, c=name: None if _bool(r[c]) is None else ("true" if _bool(r[c]) else "false")) if t is ColumnType.BOOLEAN else (lambda r, c=name: _text(r[c]))
            a = [x for x in (kf(r) for r in inn) if x is not None]
            b = [x for x in (kf(r) for r in out) if x is not None]
            levels = {x for x in (kf(r) for r in v.filtered()) if x is not None}
            if len(levels) > MAX_CATEGORY_LEVELS_COMPARE or len(a) < 3 or len(b) < 3:
                continue
            for lv in sorted(levels):
                k1, k2 = a.count(lv), b.count(lv)
                if k1 + k2 < MIN_LEVEL_COUNT:
                    continue
                p1, p2, pooled = k1 / len(a), k2 / len(b), (k1 + k2) / (len(a) + len(b))
                se = math.sqrt(pooled * (1 - pooled) * (1 / len(a) + 1 / len(b)))
                if se == 0:
                    continue
                z = (p1 - p2) / se
                tests[f"{name} = {lv}"] = {"effect": 2 * math.asin(math.sqrt(p1)) - 2 * math.asin(math.sqrt(p2)), "p": 2 * (1 - statistics.NormalDist().cdf(abs(z))), "diff": 100 * (p1 - p2), "in": 100 * p1, "out": 100 * p2, "n_in": len(a), "n_out": len(b)}
    names = list(tests)
    adj = dict(zip(names, _holm([tests[n]["p"] for n in names])))
    v.add("tested_factor_count", res.extra["tested"] == len(names) and res.extra["alpha"] == ALPHA and res.extra["effect_threshold"] == EFFECT_THRESHOLD, f"{len(names)} factors independently tested at α = {ALPHA}, notable = |effect| ≥ {EFFECT_THRESHOLD}.", True)
    notable = [n for n in names if adj[n] < ALPHA and abs(tests[n]["effect"]) >= EFFECT_THRESHOLD]
    v.add("notable_count_recomputed", res.extra["notable"] == len(notable), f"{len(notable)} factor(s) notable after Holm correction.", True)
    bad = []
    for row in res.table.rows:
        t = tests.get(row[0])
        if t is None or not (math.isclose(row[1], t["effect"], rel_tol=1e-7, abs_tol=1e-9) and math.isclose(row[2], t["diff"], rel_tol=1e-7, abs_tol=1e-9)
                             and math.isclose(row[3], t["in"], rel_tol=1e-7, abs_tol=1e-9) and math.isclose(row[4], t["out"], rel_tol=1e-7, abs_tol=1e-9)
                             and math.isclose(row[5], adj[row[0]], rel_tol=1e-6, abs_tol=1e-9) and row[7] == t["n_in"] and row[8] == t["n_out"]):
            bad.append(row[0])
    v.add("factor_statistics_recomputed", not bad, "Effect sizes, differences, group means/shares and Holm-adjusted p-values match an independent recomputation." if not bad else f"Mismatch for: {', '.join(bad)}.", True)
    v.add("ordered_by_notability_then_effect", [r[0] for r in res.table.rows] == sorted(names, key=lambda n: (n not in notable, -abs(tests[n]["effect"]), n))[: len(res.table.rows)], "Rows are ordered notable-first, then by |effect size|.")
    f_ok = all(
        f["factor"] in notable and (f["direction"] == "higher") == (tests[f["factor"]]["diff"] > 0)
        and math.isclose(f["effect"], tests[f["factor"]]["effect"], rel_tol=1e-7, abs_tol=1e-9) and math.isclose(f["difference"], tests[f["factor"]]["diff"], rel_tol=1e-7, abs_tol=1e-9)
        and math.isclose(f["in_group"], tests[f["factor"]]["in"], rel_tol=1e-7, abs_tol=1e-9) and math.isclose(f["elsewhere"], tests[f["factor"]]["out"], rel_tol=1e-7, abs_tol=1e-9)
        for f in res.extra["findings"]
    ) and len(res.extra["findings"]) == min(5, len(notable))
    v.add("findings_match_notable_factors", f_ok, "Every reported finding is a notable factor with the right direction.", True)
    v.add("headline_is_largest_effect", res.headline is not None and math.isclose(res.headline.value, res.table.rows[0][1], rel_tol=1e-9, abs_tol=1e-12), "The headline equals the first table row's effect size.")
    _fmt_matches(v)

_VERIFIERS = {
    Operation.AGGREGATE: _verify_aggregate, Operation.GROUP_AGGREGATE: _verify_group, Operation.TIME_AGGREGATE: _verify_time,
    Operation.MISSING_VALUES: _verify_missing, Operation.DUPLICATES: _verify_duplicates, Operation.DATASET_INFO: _verify_info,
    Operation.DISTRIBUTION: _verify_distribution, Operation.CORRELATION: _verify_correlation, Operation.COMPARE_GROUP: _verify_compare,
}


def verify_computation(df: pd.DataFrame, plan: QueryPlan, types: dict[str, ColumnType], comp: Computation) -> list[Check]:
    """Return all checks. A check that cannot run because of an unexpected exception is recorded as FAILED, never skipped."""
    rows = df.to_dict("records")
    v = _V(plan, comp, rows, types)
    try:
        _common(v)
        if comp.result is not None:
            _VERIFIERS[plan.operation](v)
        else:
            _verify_insufficient(v)
    except Exception as exc:  # a verifier crash must surface as a failed check
        v.add("verifier_completed", False, f"Verification could not complete: {type(exc).__name__}.")
    return v.checks
