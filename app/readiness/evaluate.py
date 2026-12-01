"""Readiness evaluation. Separate from the quality score and judged in the context of the intended analysis.

Status: BLOCKED only when a required operation cannot safely proceed (missing/ill-typed target, no usable rows, ...);
NEEDS_REVIEW when unresolved recommendations or risks remain; PASSED otherwise. Missing values and outliers alone never block.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from app.readiness.workspace import Workspace
from app.schemas.readiness import (
    ColumnReadiness,
    Issue,
    ReadinessCheck,
    ReadinessState,
    ReadinessSummary,
    RecKind,
    TaskSpec,
)

MAX_CATEGORY_LEVELS = 10  # the regression engine dummy-codes categorical covariates up to this many levels


def _numeric(s: pd.Series) -> bool:
    return pd.api.types.is_numeric_dtype(s.dtype) and not pd.api.types.is_bool_dtype(s.dtype)


def _check(code: str, level: str, message: str, column: str | None = None, action: str | None = None) -> ReadinessCheck:
    return ReadinessCheck(code=code, level=level, message=message, column=column, action=action)  # type: ignore[arg-type]


def _convertible(col: ColumnReadiness | None, kind: RecKind) -> bool:
    return bool(col and col.recommendation and col.recommendation.kind is kind and col.status == "needs_action")


def _numeric_feature_check(ws: Workspace, name: str, cols: dict[str, ColumnReadiness], role: str, out: list[ReadinessCheck]) -> bool:
    """True if `name` is usable as a numeric column; otherwise appends the reason."""
    if name not in ws.typed.columns:
        out.append(_check("column_missing", "blocking", f"The {role} column '{name}' does not exist in the working dataset.", name))
        return False
    s = ws.typed[name]
    if _numeric(s):
        return True
    if _convertible(cols.get(name), RecKind.CONVERT_NUMERIC):
        out.append(_check("needs_numeric_conversion", "blocking", f"The {role} '{name}' is stored as text but looks numeric. This analysis needs numbers.", name, "Convert it to a number (review any values that cannot be converted)."))
    else:
        out.append(_check("not_numeric", "blocking", f"The {role} '{name}' is {cols[name].current_label.lower()} and cannot be used as a number.", name))
    return False


def _task_checks(ws: Workspace, cols: dict[str, ColumnReadiness], task: TaskSpec) -> list[ReadinessCheck]:
    out: list[ReadinessCheck] = []
    df = ws.typed
    n = len(df)
    if task.type == "eda":
        for c in ([task.target] if task.target else []) + task.predictors:
            if c not in df.columns:
                out.append(_check("column_missing", "blocking", f"Column '{c}' does not exist.", c))
            elif df[c].notna().sum() == 0:
                out.append(_check("column_empty", "blocking", f"Column '{c}' has no values to summarise.", c))
        return out

    if task.type == "correlation":
        two = ([task.target] if task.target else []) + task.predictors
        if len(two) != 2:
            out.append(_check("needs_two_columns", "blocking", "Correlation needs exactly two columns."))
            return out
        if two[0] == two[1]:
            out.append(_check("same_column", "blocking", "Choose two different columns.", two[0]))
            return out
        ok = all([_numeric_feature_check(ws, c, cols, "column", out) for c in two])
        if ok and len(df[two].dropna()) < 3:
            out.append(_check("too_few_pairs", "blocking", f"Only {len(df[two].dropna())} complete pair(s) remain; at least 3 are needed."))
        return out

    if task.type == "regression":
        if not task.target:
            out.append(_check("target_missing", "blocking", "Choose a target (outcome) column."))
            return out
        tgt_ok = _numeric_feature_check(ws, task.target, cols, "target", out)
        if not task.predictors:
            out.append(_check("no_predictors", "blocking", "Choose at least one predictor."))
        usable_preds: list[str] = []
        for p in task.predictors:
            if p == task.target:
                out.append(_check("target_as_predictor", "blocking", f"'{p}' is both the target and a predictor (target leakage).", p))
                continue
            if p not in df.columns:
                out.append(_check("column_missing", "blocking", f"Predictor '{p}' does not exist.", p))
                continue
            s = df[p]
            col = cols.get(p)
            if s.dropna().nunique() <= 1:
                out.append(_check("constant_predictor", "review", f"Predictor '{p}' is constant or empty and adds nothing.", p, "Remove it from the model."))
                continue
            if col and col.semantic_type == "identifier":
                out.append(_check("identifier_as_feature", "review", f"'{p}' looks like an identifier. Using it as a numeric feature treats an ID as a quantity.", p, "Remove it, or override if you are sure."))
            if _numeric(s) or pd.api.types.is_bool_dtype(s.dtype):
                usable_preds.append(p)
            elif _convertible(col, RecKind.CONVERT_NUMERIC):
                out.append(_check("predictor_text_numeric", "review", f"Predictor '{p}' is text but looks numeric; it would be dummy-coded as categories.", p, "Convert it to a number if it is a measurement."))
                usable_preds.append(p)
            elif s.dropna().nunique() <= MAX_CATEGORY_LEVELS:
                usable_preds.append(p)
            else:
                out.append(_check("too_many_levels", "blocking", f"Predictor '{p}' has {s.dropna().nunique()} categories; at most {MAX_CATEGORY_LEVELS} are supported.", p))
            if tgt_ok and _numeric(s) and s.notna().sum() >= 10:
                pair = df[[task.target, p]].dropna()
                if len(pair) >= 10 and pair[p].nunique() > 1 and abs(float(np.corrcoef(pair[task.target], pair[p])[0, 1])) >= 0.999:
                    out.append(_check("possible_leakage", "review", f"'{p}' is almost perfectly correlated with the target; it may be derived from it (leakage).", p, "Check how the column is produced."))
        if tgt_ok:
            cols_used = [task.target] + [p for p in usable_preds if p in df.columns]
            complete = int(df[cols_used].dropna().shape[0])
            k = max(1, len(usable_preds))
            if complete < k + 2:
                out.append(_check("insufficient_rows", "blocking", f"Only {complete} complete row(s) remain for {k} predictor(s); a regression cannot be fitted."))
            else:
                if complete < 10 * (k + 1):
                    out.append(_check("few_observations", "review", f"{complete} complete rows for {k} predictor(s) is small (rule of thumb: ≥ {10 * (k + 1)}). Estimates will be imprecise.", None))
                lost = n - complete
                if n and lost / n > 0.2:
                    out.append(_check("missing_rows_dropped", "review", f"{lost:,} of {n:,} rows ({lost / n:.0%}) have a missing value in the used columns and will be dropped.", None, "Decide how to handle missing values."))
        return out

    if task.type == "classification":
        if not task.target or task.target not in df.columns:
            out.append(_check("target_missing", "blocking", "Choose an existing target (label) column."))
            return out
        y = df[task.target].dropna()
        counts = y.value_counts()
        if len(counts) < 2:
            out.append(_check("single_class", "blocking", f"Target '{task.target}' has fewer than two classes.", task.target))
        else:
            if len(counts) > 50:
                out.append(_check("many_classes", "review", f"Target '{task.target}' has {len(counts)} distinct values; it may be continuous rather than a label.", task.target))
            if int(counts.min()) < 2:
                out.append(_check("tiny_class", "blocking", "At least one class has a single example; it cannot be split into training and validation data.", task.target))
            ratio = float(counts.min() / counts.max())
            if ratio < 0.2:
                out.append(_check("class_imbalance", "review", f"Class imbalance: the smallest class is {ratio:.0%} of the largest ({int(counts.min())} vs {int(counts.max())}). Accuracy can mislead; consider stratified validation.", task.target))
        for p in task.predictors:
            if p not in df.columns:
                out.append(_check("column_missing", "blocking", f"Feature '{p}' does not exist.", p))
            elif p == task.target:
                out.append(_check("target_as_predictor", "blocking", f"'{p}' is both the target and a feature (leakage).", p))
            elif cols.get(p) and cols[p].semantic_type == "identifier":
                out.append(_check("identifier_as_feature", "review", f"'{p}' looks like an identifier and rarely generalises.", p))
        if not task.predictors:
            out.append(_check("no_predictors", "blocking", "Choose at least one feature."))
        return out

    if task.type == "time_series":
        tc = task.time_column
        if not tc or tc not in df.columns:
            out.append(_check("time_column_missing", "blocking", "Choose an existing time column."))
            return out
        t = df[tc]
        if not pd.api.types.is_datetime64_any_dtype(t.dtype):
            if _convertible(cols.get(tc), RecKind.CONVERT_DATETIME):
                out.append(_check("time_not_parsed", "blocking", f"'{tc}' is stored as text but looks like dates. Convert it first.", tc, "Convert it to a date (choose the format if it is ambiguous)."))
            else:
                out.append(_check("time_not_datetime", "blocking", f"'{tc}' cannot be read as dates.", tc))
            return out
        if t.isna().any():
            out.append(_check("missing_timestamps", "review", f"{int(t.isna().sum()):,} row(s) have no timestamp and cannot be ordered.", tc))
        td = t.dropna()
        if td.duplicated().any():
            out.append(_check("duplicate_timestamps", "review", f"{int(td.duplicated().sum()):,} duplicate timestamp(s); a series needs one value per time or an aggregation rule.", tc))
        diffs = td.sort_values().diff().dropna()
        if len(diffs) > 2 and diffs.dt.total_seconds().mean() > 0 and diffs.dt.total_seconds().std() / diffs.dt.total_seconds().mean() > 0.5:
            out.append(_check("irregular_intervals", "info", "Time steps are irregular (gaps of different sizes); resampling may be needed.", tc))
        if task.target:
            _numeric_feature_check(ws, task.target, cols, "target", out)
        out.append(_check("leakage_note", "info", "Validate with time-ordered splits only; shuffling mixes future data into training."))
        return out
    return out


def evaluate(ws: Workspace, columns: list[ColumnReadiness], issues: list[Issue], task: TaskSpec | None) -> ReadinessSummary:
    cols = {c.name: c for c in columns}
    checks: list[ReadinessCheck] = []
    n, m = ws.typed.shape
    if n == 0 or m == 0:
        checks.append(_check("empty_dataset", "blocking", "The dataset has no rows or no columns."))
    for c in columns:
        r = c.recommendation
        if r is not None and c.status == "needs_action":
            if r.kind in (RecKind.CONVERT_NUMERIC, RecKind.CONVERT_DATETIME, RecKind.CONVERT_BOOLEAN, RecKind.CONVERT_TEXT):
                checks.append(_check("type_mismatch", "review", f"'{c.name}' is stored as {c.current_label.lower()} but looks like {r.target_label.lower()} ({r.confidence.value} confidence).", c.name, "Review the recommendation."))
            elif r.kind is RecKind.NORMALIZE_CATEGORIES:
                checks.append(_check("inconsistent_categories", "review", f"'{c.name}' has labels that may be inconsistent.", c.name, "Review the suggested mapping."))
            else:
                checks.append(_check("missing_markers", "info", f"'{c.name}' contains marker-like values ({r.stats.marker_values:,}).", c.name))
    for i in issues:
        if i.code in ("duplicate_column_names", "infinite_values", "possible_wrong_delimiter"):
            checks.append(_check(i.code, "review", i.message, i.column, i.action))
        elif i.code in ("duplicate_rows", "ambiguous_date_format"):
            checks.append(_check(i.code, "review" if i.code == "ambiguous_date_format" else "info", i.message, i.column, i.action))
    if task is not None:
        checks.extend(_task_checks(ws, cols, task))

    levels = {c.level for c in checks}
    status = ReadinessState.BLOCKED if "blocking" in levels else ReadinessState.NEEDS_REVIEW if "review" in levels else ReadinessState.PASSED
    scope = "for this analysis" if task else "in general (some checks depend on the analysis you choose)"
    headline = {
        ReadinessState.PASSED: f"No blocking or open review items {scope}.",
        ReadinessState.NEEDS_REVIEW: f"{sum(1 for c in checks if c.level == 'review')} item(s) to review {scope}; the analysis is not blocked.",
        ReadinessState.BLOCKED: f"{sum(1 for c in checks if c.level == 'blocking')} blocking issue(s) {scope}. Resolve them before analysing.",
    }[status]
    return ReadinessSummary(status=status, task=task, headline=headline, checks=checks)
