"""Plan validation: reject anything outside the allowlist before any data is touched."""

from __future__ import annotations

import difflib
import math
from dataclasses import dataclass
from datetime import datetime

from app.engine.plan import (
    Aggregation,
    Filter,
    FilterOp,
    Operation,
    QueryPlan,
)
from app.schemas.profile import ColumnType

NUMERIC_ONLY_AGGS = {Aggregation.SUM, Aggregation.MEAN, Aggregation.MEDIAN, Aggregation.MIN, Aggregation.MAX}

# Per operation: fields that must be set / may be set (anything else set is an unexpected parameter).
_REQUIRED: dict[Operation, set[str]] = {
    Operation.DATASET_INFO: set(),
    Operation.AGGREGATE: {"aggregation"},
    Operation.GROUP_AGGREGATE: {"aggregation", "group_by"},
    Operation.MISSING_VALUES: set(),
    Operation.DUPLICATES: set(),
    Operation.DISTRIBUTION: {"metric"},
    Operation.TIME_AGGREGATE: {"aggregation", "date_column", "time_grain"},
    Operation.CORRELATION: {"columns"},
    Operation.COMPARE_GROUP: {"group_by", "group_value", "metric"},
}
_ALLOWED: dict[Operation, set[str]] = {
    Operation.DATASET_INFO: set(),
    Operation.AGGREGATE: {"aggregation", "metric", "filters"},
    Operation.GROUP_AGGREGATE: {"aggregation", "metric", "group_by", "filters", "sort", "limit", "include_share", "min_group_size"},
    Operation.MISSING_VALUES: {"columns", "filters"},
    Operation.DUPLICATES: {"columns", "filters"},
    Operation.DISTRIBUTION: {"metric", "filters", "limit"},
    Operation.TIME_AGGREGATE: {"aggregation", "metric", "date_column", "time_grain", "filters"},
    Operation.CORRELATION: {"columns", "correlation_method", "filters"},
    Operation.COMPARE_GROUP: {"group_by", "group_value", "metric", "filters"},
}
_FIELDS = ("metric", "aggregation", "group_by", "date_column", "time_grain", "columns", "correlation_method", "sort", "limit", "group_value", "min_group_size")


@dataclass(frozen=True)
class PlanIssue:
    code: str
    field: str
    message: str

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "field": self.field, "message": self.message}


def _suggest(name: str, columns: list[str]) -> str:
    close = difflib.get_close_matches(name, columns, n=1, cutoff=0.6)
    return f" Did you mean '{close[0]}'?" if close else ""


def _parse_date(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.strip())
    except ValueError:
        return None


def _is_number(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


def _check_filter(f: Filter, index: int, types: dict[str, ColumnType], issues: list[PlanIssue]) -> None:
    field = f"filters[{index}]"
    if f.column not in types:
        issues.append(PlanIssue("unknown_column", field, f"Unknown column '{f.column}'.{_suggest(f.column, list(types))}"))
        return
    ctype = types[f.column]
    if f.op in (FilterOp.IS_NULL, FilterOp.NOT_NULL):
        if f.value is not None:
            issues.append(PlanIssue("unexpected_parameter", field, f"Operator '{f.op.value}' takes no value."))
        return
    if f.value is None or (isinstance(f.value, list) and not f.value):
        issues.append(PlanIssue("missing_parameter", field, f"Operator '{f.op.value}' needs a value."))
        return
    is_list = isinstance(f.value, list)
    if f.op in (FilterOp.IN, FilterOp.NOT_IN) and not is_list:
        issues.append(PlanIssue("invalid_filter_value", field, f"Operator '{f.op.value}' needs a list of values."))
        return
    if f.op not in (FilterOp.IN, FilterOp.NOT_IN) and is_list:
        issues.append(PlanIssue("invalid_filter_value", field, f"Operator '{f.op.value}' needs a single value."))
        return
    values = f.value if is_list else [f.value]
    if len(values) > 100:
        issues.append(PlanIssue("invalid_filter_value", field, "At most 100 values per filter."))
        return
    ordered = f.op in (FilterOp.GT, FilterOp.GTE, FilterOp.LT, FilterOp.LTE)
    if ctype is ColumnType.NUMERIC:
        if f.op is FilterOp.CONTAINS:
            issues.append(PlanIssue("incompatible_operator", field, f"'contains' is not valid for numeric column '{f.column}'."))
        elif not all(_is_number(v) for v in values):
            issues.append(PlanIssue("invalid_filter_value", field, f"Column '{f.column}' is numeric; filter values must be numbers."))
    elif ctype is ColumnType.DATETIME:
        if f.op in (FilterOp.CONTAINS, FilterOp.IN, FilterOp.NOT_IN):
            issues.append(PlanIssue("incompatible_operator", field, f"Operator '{f.op.value}' is not valid for date column '{f.column}'."))
        elif _parse_date(f.value) is None:
            issues.append(PlanIssue("invalid_filter_value", field, f"'{f.value}' is not an ISO date (YYYY-MM-DD)."))
    elif ctype is ColumnType.BOOLEAN:
        if f.op not in (FilterOp.EQ, FilterOp.NE) or not isinstance(f.value, bool):
            issues.append(PlanIssue("incompatible_operator", field, f"Boolean column '{f.column}' supports eq/ne with true or false."))
    else:  # categorical text
        if ordered:
            issues.append(PlanIssue("incompatible_operator", field, f"Operator '{f.op.value}' is not valid for text column '{f.column}'."))
        elif not all(isinstance(v, (str, int, float, bool)) for v in values):
            issues.append(PlanIssue("invalid_filter_value", field, "Filter values must be text."))


def validate_plan(plan: QueryPlan, types: dict[str, ColumnType]) -> list[PlanIssue]:
    """Return every problem found (empty list = executable). Never raises on bad plans."""
    issues: list[PlanIssue] = []
    op = plan.operation
    names = list(types)

    for fld in _REQUIRED[op]:
        value = getattr(plan, fld)
        if value is None or value == []:
            issues.append(PlanIssue("missing_parameter", fld, f"'{fld}' is required for {op.value}."))
    for fld in _FIELDS:
        value = getattr(plan, fld)
        if value not in (None, []) and fld not in _ALLOWED[op]:
            issues.append(PlanIssue("unexpected_parameter", fld, f"'{fld}' is not used by {op.value}."))
    if plan.filters and "filters" not in _ALLOWED[op]:
        issues.append(PlanIssue("unexpected_parameter", "filters", f"Filters are not supported for {op.value}."))
    if plan.include_share and "include_share" not in _ALLOWED[op]:
        issues.append(PlanIssue("unexpected_parameter", "include_share", f"'include_share' is not used by {op.value}."))
    if issues:
        return issues

    def column(field: str, name: str | None, allowed: set[ColumnType] | None = None, label: str = "") -> ColumnType | None:
        if name is None:
            return None
        if name not in types:
            issues.append(PlanIssue("unknown_column", field, f"Unknown column '{name}'.{_suggest(name, names)}"))
            return None
        if allowed is not None and types[name] not in allowed:
            issues.append(PlanIssue(
                "incompatible_type", field,
                f"Column '{name}' is {types[name].value}; {label or field} needs {' or '.join(sorted(t.value for t in allowed))}.",
            ))
            return None
        return types[name]

    for i, f in enumerate(plan.filters):
        _check_filter(f, i, types, issues)

    if op is Operation.AGGREGATE or op is Operation.GROUP_AGGREGATE:
        agg = plan.aggregation
        assert agg is not None
        if agg in NUMERIC_ONLY_AGGS:
            if plan.metric is None:
                issues.append(PlanIssue("missing_parameter", "metric", f"Aggregation '{agg.value}' needs a metric column."))
            else:
                column("metric", plan.metric, {ColumnType.NUMERIC})
        elif agg is Aggregation.NUNIQUE:
            if plan.metric is None:
                issues.append(PlanIssue("missing_parameter", "metric", "'nunique' needs a column."))
            else:
                column("metric", plan.metric)
        elif plan.metric is not None:  # count of a column's non-missing values
            column("metric", plan.metric)
        if op is Operation.GROUP_AGGREGATE:
            gtype = column("group_by", plan.group_by, {ColumnType.CATEGORICAL, ColumnType.BOOLEAN})
            if gtype is not None and plan.group_by == plan.metric:
                issues.append(PlanIssue("invalid_parameter", "group_by", "group_by and metric must be different columns."))
            if plan.include_share and agg not in (Aggregation.SUM, Aggregation.COUNT):
                issues.append(PlanIssue("invalid_parameter", "include_share", "Shares of total are only defined for sum and count."))
    elif op is Operation.MISSING_VALUES or op is Operation.DUPLICATES:
        for name in plan.columns or []:
            column("columns", name)
        if plan.columns and len(set(plan.columns)) != len(plan.columns):
            issues.append(PlanIssue("invalid_parameter", "columns", "Duplicate column names."))
    elif op is Operation.DISTRIBUTION:
        column("metric", plan.metric)
    elif op is Operation.TIME_AGGREGATE:
        column("date_column", plan.date_column, {ColumnType.DATETIME})
        agg = plan.aggregation
        assert agg is not None
        if agg in NUMERIC_ONLY_AGGS:
            if plan.metric is None:
                issues.append(PlanIssue("missing_parameter", "metric", f"Aggregation '{agg.value}' needs a metric column."))
            else:
                column("metric", plan.metric, {ColumnType.NUMERIC})
        elif plan.metric is not None:
            column("metric", plan.metric)
    elif op is Operation.COMPARE_GROUP:
        column("group_by", plan.group_by, {ColumnType.CATEGORICAL, ColumnType.BOOLEAN})
        column("metric", plan.metric, {ColumnType.NUMERIC})
        if plan.group_by == plan.metric:
            issues.append(PlanIssue("invalid_parameter", "group_by", "group_by and metric must be different columns."))
        if not (plan.group_value or "").strip():
            issues.append(PlanIssue("missing_parameter", "group_value", "group_value must name the group to compare."))
    elif op is Operation.CORRELATION:
        cols = plan.columns or []
        if len(cols) != 2 or cols[0] == cols[1]:
            issues.append(PlanIssue("invalid_parameter", "columns", "Correlation needs exactly two different columns."))
        else:
            for name in cols:
                column("columns", name, {ColumnType.NUMERIC})
    return issues
