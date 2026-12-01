"""Transformation engine: validate → preview → apply, for a closed allowlist of operations.

Rules enforced here (not in the frontend):
* a conversion with values that cannot be converted is BLOCKED unless the spec explicitly chooses `to_missing` *and*
  carries `approved_failed_as_missing=true`; failures are always counted and reported;
* destructive operations (drop rows/columns, outlier treatment) require `approved=true`;
* every operation is deterministic, so replaying the stored specs on the original file reproduces the working dataset.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd
from pydantic import TypeAdapter

from app.core.exceptions import InvalidTransformError, TransformBlockedError
from app.readiness.cells import classify, display, stripped_values
from app.readiness.infer import friendly_dtype
from app.readiness.parsing import DATE_FORMATS, MAX_SAFE_INT, parse_dates, parse_numbers
from app.readiness.workspace import Workspace
from app.schemas.readiness import (
    ConvertBoolean,
    ConvertDatetime,
    ConvertNumeric,
    ConvertText,
    DropColumns,
    DropDuplicates,
    DropRowsMissing,
    Impute,
    NormalizeCategories,
    PreviewRow,
    SetMissingMarkers,
    TransformPreview,
    TransformSpec,
    TreatOutliers,
)

SAMPLE_ROWS = 12
MAX_POSITIONS = 500


@dataclass
class Plan:
    """What a transformation would do, computed once and used by both preview and apply."""

    kind: str
    columns: list[str]
    result: pd.Series | None = None  # new typed values for single-column ops
    keep: pd.Series | None = None  # row filter for row-removing ops
    drop_columns: list[str] = field(default_factory=list)
    rows_before: int = 0
    rows_after: int = 0
    affected: int = 0
    converted: int = 0
    failed: int = 0
    new_missing: int = 0
    previous_type: str | None = None
    new_type: str | None = None
    warnings: list[str] = field(default_factory=list)
    blocking: list[str] = field(default_factory=list)
    needs_approval: bool = False
    status: pd.Series | None = None  # per-row status for the sample
    proposed_text: pd.Series | None = None
    details: dict[str, Any] = field(default_factory=dict)
    summary: str = ""

    @property
    def can_apply(self) -> bool:
        return not self.blocking


def _col(ws: Workspace, name: str) -> str:
    if name not in ws.typed.columns:
        raise InvalidTransformError(f"Unknown column '{name}'.")
    return name


def _fmt_type(series: pd.Series) -> str:
    return friendly_dtype(series.dtype)


def _handle_failures(plan: Plan, policy: str, approved: bool, failed: int, markers: int, what: str) -> None:
    lost = failed + markers
    plan.failed = lost
    if lost == 0:
        return
    parts = []
    if failed:
        parts.append(f"{failed:,} value(s) cannot be read as {what}")
    if markers:
        parts.append(f"{markers:,} missing-marker string(s) (e.g. 'NA', 'unknown')")
    msg = " and ".join(parts)
    if policy == "abort":
        plan.blocking.append(f"{msg}. Choose how to handle them: keep the column as it is, or convert and set them to missing (requires approval).")
    elif not approved:
        plan.blocking.append(f"{msg}. Setting them to missing requires your explicit approval.")
        plan.needs_approval = True
    else:
        plan.new_missing = lost
        plan.warnings.append(f"{lost:,} value(s) will become missing: they could not be converted.")
    plan.needs_approval = plan.needs_approval or policy == "to_missing"


def _status_for_conversion(masks, ok: pd.Series, index: pd.Index) -> pd.Series:
    s = pd.Series("unchanged", index=index, dtype=object)
    s[masks.value & ok] = "valid_conversion"
    s[(masks.value & ~ok) | masks.marker] = "requires_handling"
    return s


# --------------------------------------------------------------------------------------------- conversions
def _plan_numeric(ws: Workspace, spec: ConvertNumeric) -> Plan:
    col = _col(ws, spec.column)
    raw = ws.raw[col]
    masks = classify(raw)
    vals = stripped_values(raw, masks)
    plan = Plan("convert_numeric", [col], rows_before=len(raw), rows_after=len(raw), previous_type=_fmt_type(ws.typed[col]))
    num = parse_numbers(vals)
    full = pd.Series(np.nan, index=raw.index, dtype=float)
    full[vals.index] = num.parsed
    ok = full.notna()
    plan.converted, plan.affected = int(ok.sum()), int(masks.value.sum() + masks.marker.sum())
    if plan.converted == 0:
        plan.blocking.append("No value can be read as a number; the conversion would remove all data.")
    _handle_failures(plan, spec.failed_policy, spec.approved_failed_as_missing, int(num.failed.sum()), int(masks.marker.sum()), "numbers")
    parsed = full.dropna()
    integer = len(parsed) > 0 and bool((parsed % 1 == 0).all()) and bool(parsed.abs().max() <= MAX_SAFE_INT)
    if len(parsed) and float(parsed.abs().max()) > MAX_SAFE_INT:
        plan.warnings.append("Some values exceed 2^53; floating-point conversion loses precision.")
    if num.currency_symbols:
        plan.details["unit"] = " ".join(sorted(num.currency_symbols))
        plan.warnings.append("Currency symbol(s) " + " ".join(sorted(num.currency_symbols)) + " are removed from the values and recorded as the column's unit.")
    if num.has_percent:
        plan.warnings.append("'%' values keep their number (50% becomes 50, not 0.5).")
    if num.leading_zero:
        plan.warnings.append(f"{num.leading_zero} value(s) have leading zeros that will be lost. If this is an identifier, keep it as text.")
    use_int = integer and not full.isna().any()
    result = full.astype("int64") if use_int else full
    plan.result, plan.new_type = result, "Whole number" if use_int else "Decimal number"
    plan.status = _status_for_conversion(masks, ok, raw.index)
    plan.proposed_text = full.map(lambda v: None if pd.isna(v) else (str(int(v)) if float(v).is_integer() else repr(float(v))))
    plan.summary = f"Convert '{col}' from text to {plan.new_type.lower()}."
    return plan


def _plan_datetime(ws: Workspace, spec: ConvertDatetime) -> Plan:
    col = _col(ws, spec.column)
    if spec.format not in DATE_FORMATS:
        raise InvalidTransformError("Unsupported date format. Choose one of the formats offered by the recommendation.")
    raw = ws.raw[col]
    masks = classify(raw)
    vals = stripped_values(raw, masks)
    plan = Plan("convert_datetime", [col], rows_before=len(raw), rows_after=len(raw), previous_type=_fmt_type(ws.typed[col]))
    parsed = parse_dates(vals, spec.format)
    full = pd.Series(pd.NaT, index=raw.index, dtype="datetime64[ns]")
    full[vals.index] = parsed
    ok = full.notna()
    plan.converted, plan.affected = int(ok.sum()), int(masks.value.sum() + masks.marker.sum())
    if plan.converted == 0:
        plan.blocking.append("No value matches the chosen format.")
    _handle_failures(plan, spec.failed_policy, spec.approved_failed_as_missing, int((~parsed.notna()).sum()), int(masks.marker.sum()), "dates in the chosen format")
    yrs = full.dropna().dt.year
    if len(yrs) and ((yrs < 1900).any() or (yrs > 2100).any()):
        plan.warnings.append("Some dates fall outside 1900–2100; check them.")
    plan.result, plan.new_type = full, "Date / time"
    plan.status = _status_for_conversion(masks, ok, raw.index)
    plan.proposed_text = full.map(lambda v: None if pd.isna(v) else v.isoformat(sep=" ").replace(" 00:00:00", ""))
    plan.summary = f"Convert '{col}' to dates using the format {spec.format}."
    return plan


def _plan_boolean(ws: Workspace, spec: ConvertBoolean) -> Plan:
    col = _col(ws, spec.column)
    mapping = {str(k).strip().lower(): bool(v) for k, v in spec.mapping.items()}
    if len(set(mapping.values())) < 2:
        raise InvalidTransformError("The mapping must send at least one value to true and one to false.")
    raw = ws.raw[col]
    masks = classify(raw)
    vals = stripped_values(raw, masks)
    plan = Plan("convert_boolean", [col], rows_before=len(raw), rows_after=len(raw), previous_type=_fmt_type(ws.typed[col]))
    mapped = vals.str.lower().map(mapping)
    full = pd.Series(np.nan, index=raw.index, dtype=object)
    full[vals.index] = mapped
    ok = full.notna()
    plan.converted, plan.affected = int(ok.sum()), int(masks.value.sum() + masks.marker.sum())
    if plan.converted == 0:
        plan.blocking.append("No value is covered by the mapping.")
    _handle_failures(plan, spec.failed_policy, spec.approved_failed_as_missing, int(mapped.isna().sum()), int(masks.marker.sum()), "yes/no values with this mapping")
    plan.result = full.astype(bool) if not full.isna().any() else full
    plan.new_type = "Yes / No"
    plan.status = _status_for_conversion(masks, ok, raw.index)
    plan.proposed_text = full.map(lambda v: None if pd.isna(v) else ("true" if v else "false"))
    plan.summary = "Convert '" + col + "' to yes/no: " + ", ".join(f"{k} → {'true' if v else 'false'}" for k, v in mapping.items()) + "."
    return plan


def _plan_text(ws: Workspace, spec: ConvertText) -> Plan:
    col = _col(ws, spec.column)
    raw = ws.raw[col]
    masks = classify(raw)
    plan = Plan("convert_text", [col], rows_before=len(raw), rows_after=len(raw), previous_type=_fmt_type(ws.typed[col]), new_type="Text")
    result = raw.astype(object).where(~masks.missing, np.nan)
    plan.result = result
    plan.converted = plan.affected = int(masks.value.sum() + masks.marker.sum())
    before = ws.typed[col].astype(object).map(display)
    after = result.map(display)
    changed = (before.fillna("") != after.fillna(""))
    plan.status = pd.Series("unchanged", index=raw.index, dtype=object).mask(changed, "changed")
    plan.proposed_text = after
    if int(changed.sum()):
        plan.warnings.append(f"{int(changed.sum()):,} value(s) are restored to their original text (e.g. leading zeros).")
    plan.summary = f"Keep '{col}' as text exactly as written in the file."
    return plan


# --------------------------------------------------------------------------------------------- cleaning
def _plan_markers(ws: Workspace, spec: SetMissingMarkers) -> Plan:
    col = _col(ws, spec.column)
    wanted = {m.strip().lower() for m in spec.markers}
    raw = ws.raw[col]
    hit = raw.astype(object).map(lambda v: isinstance(v, str) and v.strip().lower() in wanted)
    plan = Plan("set_missing_markers", [col], rows_before=len(raw), rows_after=len(raw), previous_type=_fmt_type(ws.typed[col]), affected=int(hit.sum()))
    res = ws.typed[col].copy()
    if hit.any():
        res = res.astype(object) if not pd.api.types.is_float_dtype(res.dtype) else res
        res[hit] = np.nan
    plan.result, plan.new_type, plan.new_missing, plan.converted = res, _fmt_type(res), int(hit.sum()), int(hit.sum())
    plan.status = pd.Series("unchanged", index=raw.index, dtype=object).mask(hit, "becomes_missing")
    plan.proposed_text = res.map(display)
    if plan.affected == 0:
        plan.blocking.append("None of the chosen markers occur in this column.")
    plan.warnings.append("Only the exact strings you chose are changed. Markers such as 'unknown' can be genuine categories.")
    plan.summary = f"Treat {', '.join(repr(m) for m in spec.markers[:4])} in '{col}' as missing values."
    return plan


def _plan_normalize(ws: Workspace, spec: NormalizeCategories) -> Plan:
    col = _col(ws, spec.column)
    s = ws.typed[col]
    plan = Plan("normalize_categories", [col], rows_before=len(s), rows_after=len(s), previous_type=_fmt_type(s), new_type=_fmt_type(s))
    if pd.api.types.is_numeric_dtype(s.dtype):
        raise InvalidTransformError("Category normalisation applies to text columns.")
    mapped = s.map(lambda v: spec.mapping.get(v, v) if isinstance(v, str) else v)
    changed = (mapped != s) & s.notna()
    plan.result, plan.affected, plan.converted = mapped, int(changed.sum()), int(changed.sum())
    plan.status = pd.Series("unchanged", index=s.index, dtype=object).mask(changed, "changed")
    plan.proposed_text = mapped.map(display)
    if plan.affected == 0:
        plan.blocking.append("No value matches the mapping.")
    plan.warnings.append("Labels are merged only as you specified; the original values are kept in the transformation record.")
    plan.summary = f"Rename {len(spec.mapping)} label(s) in '{col}' to their canonical form."
    return plan


def _row_plan(kind: str, ws: Workspace, remove: pd.Series, approved: bool, label: str, columns: list[str]) -> Plan:
    n = len(ws.typed)
    plan = Plan(kind, columns, rows_before=n, rows_after=n - int(remove.sum()), affected=int(remove.sum()), needs_approval=True)
    plan.keep = ~remove
    plan.status = pd.Series("unchanged", index=ws.typed.index, dtype=object).mask(remove, "removed")
    if not approved:
        plan.blocking.append("Removing rows is destructive and requires your explicit approval.")
    if plan.affected == 0:
        plan.blocking.append(f"No rows match: {label}.")
    if plan.rows_after == 0:
        plan.blocking.append("This would remove every row.")
    plan.warnings.append(f"{plan.affected:,} row(s) will be removed from the working dataset. The original file is not changed and you can undo this.")
    plan.summary = f"Remove {plan.affected:,} row(s): {label}."
    return plan


def _plan_dupes(ws: Workspace, spec: DropDuplicates) -> Plan:
    cols = spec.subset or list(ws.typed.columns)
    for c in cols:
        _col(ws, c)
    dup = ws.typed.duplicated(subset=cols, keep="first")
    return _row_plan("drop_duplicates", ws, dup, spec.approved, "exact duplicates of an earlier row (first occurrence kept)", cols)


def _plan_drop_missing(ws: Workspace, spec: DropRowsMissing) -> Plan:
    cols = spec.columns or list(ws.typed.columns)
    for c in cols:
        _col(ws, c)
    return _row_plan("drop_rows_missing", ws, ws.typed[cols].isna().any(axis=1), spec.approved, "rows with a missing value in " + ("any column" if not spec.columns else ", ".join(cols)), cols)


def _plan_drop_columns(ws: Workspace, spec: DropColumns) -> Plan:
    for c in spec.columns:
        _col(ws, c)
    n = len(ws.typed)
    plan = Plan("drop_columns", list(spec.columns), rows_before=n, rows_after=n, drop_columns=list(spec.columns), affected=len(spec.columns), needs_approval=True)
    if not spec.approved:
        plan.blocking.append("Dropping columns is destructive and requires your explicit approval.")
    if len(spec.columns) >= len(ws.typed.columns):
        plan.blocking.append("This would remove every column.")
    plan.warnings.append("The columns remain in the original file and can be restored by undoing this step.")
    plan.status = pd.Series("unchanged", index=ws.typed.index, dtype=object)
    plan.summary = "Drop column(s): " + ", ".join(spec.columns) + "."
    return plan


def _plan_impute(ws: Workspace, spec: Impute) -> Plan:
    col = _col(ws, spec.column)
    s = ws.typed[col]
    missing = s.isna()
    plan = Plan("impute", [col], rows_before=len(s), rows_after=len(s), previous_type=_fmt_type(s), new_type=_fmt_type(s), affected=int(missing.sum()))
    numeric = pd.api.types.is_numeric_dtype(s.dtype) and not pd.api.types.is_bool_dtype(s.dtype)
    if plan.affected == 0:
        plan.blocking.append("This column has no missing values.")
    if spec.method in ("mean", "median") and not numeric:
        raise InvalidTransformError(f"'{spec.method}' imputation needs a numeric column.")
    if spec.method == "mean":
        fill: Any = float(s.mean())
    elif spec.method == "median":
        fill = float(s.median())
    elif spec.method == "mode":
        m = s.mode(dropna=True)
        if m.empty:
            raise InvalidTransformError("The column has no values to take a mode from.")
        fill = m.iloc[0]
    else:
        if spec.value is None:
            raise InvalidTransformError("A constant value is required.")
        try:
            fill = float(spec.value) if numeric else str(spec.value)
        except (TypeError, ValueError):
            raise InvalidTransformError("The constant must be a number for a numeric column.") from None
    res = s.copy()
    if numeric and not pd.api.types.is_float_dtype(res.dtype) and not isinstance(fill, (int, np.integer)) and float(fill) % 1 != 0:
        res = res.astype(float)
    res = res.fillna(fill)
    plan.result, plan.converted = res, plan.affected
    plan.details = {"method": spec.method, "fill_value": display(fill)}
    plan.status = pd.Series("unchanged", index=s.index, dtype=object).mask(missing, "changed")
    plan.proposed_text = res.map(display)
    plan.warnings.append("Imputation invents values: it shrinks variance and can bias results. Use it only if it suits the analysis.")
    plan.summary = f"Fill {plan.affected:,} missing value(s) in '{col}' with the {spec.method}" + (f" ({display(fill)})" if spec.method != "mode" else f" ({display(fill)})") + "."
    return plan


def _plan_outliers(ws: Workspace, spec: TreatOutliers) -> Plan:
    col = _col(ws, spec.column)
    s = ws.typed[col]
    if not (pd.api.types.is_numeric_dtype(s.dtype) and not pd.api.types.is_bool_dtype(s.dtype)):
        raise InvalidTransformError("Outlier treatment needs a numeric column.")
    x = s.astype(float)
    lo, hi = outlier_bounds(x, spec.method, spec.threshold)
    flagged = (x < lo) | (x > hi)
    plan = Plan("treat_outliers", [col], rows_before=len(s), rows_after=len(s), previous_type=_fmt_type(s), new_type=_fmt_type(s), affected=int(flagged.sum()), needs_approval=True)
    plan.details = {"method": spec.method, "lower": lo, "upper": hi, "action": spec.action}
    if not spec.approved:
        plan.blocking.append("Changing or removing outliers requires your explicit approval; an outlier may be a genuine observation.")
    if plan.affected == 0:
        plan.blocking.append("No values fall outside the bounds.")
    plan.warnings.append("Outliers are not errors by default. Treat them only if you have a reason.")
    if spec.action == "clip":
        plan.result = x.clip(lower=lo, upper=hi)
        plan.converted = plan.affected
        plan.status = pd.Series("unchanged", index=s.index, dtype=object).mask(flagged, "changed")
        plan.proposed_text = plan.result.map(display)
        plan.new_type = "Decimal number"
        plan.summary = f"Clip {plan.affected:,} value(s) in '{col}' to [{lo:.4g}, {hi:.4g}] ({spec.method.upper()})."
    else:
        plan.keep = ~flagged
        plan.rows_after = plan.rows_before - plan.affected
        plan.status = pd.Series("unchanged", index=s.index, dtype=object).mask(flagged, "removed")
        if plan.rows_after == 0:
            plan.blocking.append("This would remove every row.")
        plan.summary = f"Remove {plan.affected:,} row(s) whose '{col}' lies outside [{lo:.4g}, {hi:.4g}] ({spec.method.upper()})."
    return plan


def outlier_bounds(x: pd.Series, method: str, threshold: float | None) -> tuple[float, float]:
    x = x.dropna()
    if len(x) < 4:
        return -np.inf, np.inf
    if method == "iqr":
        k = threshold or 1.5
        q1, q3 = x.quantile(0.25), x.quantile(0.75)
        return float(q1 - k * (q3 - q1)), float(q3 + k * (q3 - q1))
    k = threshold or 3.0
    sd = x.std(ddof=1)
    if not sd or np.isnan(sd):
        return -np.inf, np.inf
    return float(x.mean() - k * sd), float(x.mean() + k * sd)


_PLANNERS = {
    ConvertNumeric: _plan_numeric, ConvertDatetime: _plan_datetime, ConvertBoolean: _plan_boolean, ConvertText: _plan_text,
    SetMissingMarkers: _plan_markers, NormalizeCategories: _plan_normalize, DropDuplicates: _plan_dupes, DropRowsMissing: _plan_drop_missing,
    DropColumns: _plan_drop_columns, Impute: _plan_impute, TreatOutliers: _plan_outliers,
}


def make_plan(ws: Workspace, spec: Any) -> Plan:
    return _PLANNERS[type(spec)](ws, spec)


def spec_columns(spec: Any) -> list[str]:
    for attr in ("column",):
        if hasattr(spec, attr):
            return [getattr(spec, attr)]
    return list(getattr(spec, "columns", None) or getattr(spec, "subset", None) or [])


def preview(ws: Workspace, spec: Any) -> TransformPreview:
    plan = make_plan(ws, spec)
    sample: list[PreviewRow] = []
    if plan.status is not None:
        order = pd.Series(range(len(plan.status)), index=plan.status.index)
        priority = {"requires_handling": 0, "becomes_missing": 0, "removed": 0, "changed": 1, "valid_conversion": 2, "unchanged": 3}
        ranked = plan.status.map(priority).fillna(3).astype(int)
        idx = ranked.sort_values(kind="stable").index[:SAMPLE_ROWS]
        col = plan.columns[0] if plan.columns else None
        for i in sorted(idx, key=lambda k: int(order[k])):
            original = display(ws.raw[col].iloc[int(order[i])]) if col in ws.raw.columns else None
            if plan.kind in ("drop_duplicates", "drop_rows_missing", "treat_outliers") and plan.keep is not None:
                original = " | ".join(str(display(v)) for v in ws.typed.iloc[int(order[i])].head(4).tolist())
            proposed = None
            if plan.proposed_text is not None:
                v = plan.proposed_text.iloc[int(order[i])]
                proposed = None if v is None or (isinstance(v, float) and np.isnan(v)) else str(v)
            sample.append(PreviewRow(row=int(order[i]) + 1, original=original, proposed=proposed, status=plan.status.iloc[int(order[i])]))
    return TransformPreview(
        spec=spec.model_dump(mode="json"), summary=plan.summary, rows_before=plan.rows_before, rows_after=plan.rows_after, affected_values=plan.affected,
        converted=plan.converted, failed=plan.failed, new_missing=plan.new_missing, previous_type=plan.previous_type, new_type=plan.new_type,
        warnings=plan.warnings, blocking=plan.blocking, can_apply=plan.can_apply, needs_approval=plan.needs_approval, sample=sample,
    )


def apply(ws: Workspace, spec: Any) -> tuple[Workspace, dict[str, Any]]:
    """Apply to a *copy*; raises TransformBlockedError when the plan has blocking reasons. Returns (new workspace, report)."""
    plan = make_plan(ws, spec)
    if not plan.can_apply:
        raise TransformBlockedError(" ".join(plan.blocking), details={"blocking": plan.blocking, "failed": plan.failed})
    out = ws.copy()
    if plan.drop_columns:
        out.typed = out.typed.drop(columns=plan.drop_columns)
        out.raw = out.raw.drop(columns=plan.drop_columns)
    elif plan.keep is not None:
        out.filter_rows(plan.keep)
    elif plan.result is not None:
        out.typed[plan.columns[0]] = plan.result
    report = {
        "kind": plan.kind, "columns": plan.columns, "previous_type": plan.previous_type, "new_type": plan.new_type, "rows_before": plan.rows_before,
        "rows_after": plan.rows_after, "affected_values": plan.affected, "converted": plan.converted, "failed": plan.failed, "new_missing": plan.new_missing,
        "warnings": plan.warnings, "details": plan.details, "summary": plan.summary,
    }
    return out, report


_ADAPTER = TypeAdapter(TransformSpec)


def parse_spec(data: dict[str, Any]) -> Any:
    return _ADAPTER.validate_python(data)


def replay(ws: Workspace, specs: list[dict[str, Any]]) -> Workspace:
    """Re-apply stored specs, in order, to a fresh workspace. Deterministic."""
    for data in specs:
        ws, _ = apply(ws, parse_spec(data))
    return ws
