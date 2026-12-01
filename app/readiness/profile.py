"""Assemble the readiness report for a workspace: column analyses, dataset-level issues, overview."""

from __future__ import annotations

from typing import Any

import pandas as pd

from app.readiness.cells import classify
from app.readiness.infer import analyze_column
from app.readiness.workspace import Workspace
from app.schemas.readiness import ColumnReadiness, Issue, Overview, RecKind

CONVERT_KINDS = {RecKind.CONVERT_NUMERIC, RecKind.CONVERT_DATETIME, RecKind.CONVERT_BOOLEAN, RecKind.CONVERT_TEXT}
_RESOLVING = {"convert_numeric", "convert_datetime", "convert_boolean", "convert_text", "set_missing_markers", "normalize_categories", "impute", "treat_outliers"}


def resolved_columns(specs: list[dict[str, Any]]) -> set[str]:
    """Columns the user has already acted on (renames are not supported, so names are stable)."""
    out: set[str] = set()
    for s in specs:
        if s.get("kind") in _RESOLVING and s.get("column"):
            out.add(s["column"])
    return out


def build_columns(ws: Workspace, specs: list[dict[str, Any]], decisions: dict[str, str]) -> list[ColumnReadiness]:
    n = len(ws.typed)
    resolved = resolved_columns(specs)
    return [
        analyze_column(str(name), i, ws.raw[name], ws.typed[name], n, resolved=str(name) in resolved, decision=decisions.get(str(name)))
        for i, name in enumerate(ws.typed.columns)
    ]


def dataset_issues(ws: Workspace, columns: list[ColumnReadiness]) -> list[Issue]:
    issues: list[Issue] = []
    n, m = ws.typed.shape
    if n == 0 or m == 0:
        issues.append(Issue(code="empty_dataset", severity="error", certainty="confirmed", message="The dataset has no rows or no columns."))
        return issues
    dup = int(ws.typed.duplicated().sum())
    if dup:
        issues.append(Issue(code="duplicate_rows", severity="warning", certainty="possible", message=f"{dup:,} row(s) exactly repeat an earlier row. They may be repeated events or entry errors; nothing is removed automatically.", action="Inspect them, then decide."))
    if ws.duplicate_header_names:
        issues.append(Issue(code="duplicate_column_names", severity="error", certainty="confirmed", message="The file repeats column name(s): " + ", ".join(repr(x) for x in ws.duplicate_header_names) + ". Later copies were renamed (e.g. 'x.1') by the parser.", action="Check which column is which."))
    if m == 1 and any(sep in str(ws.typed.columns[0]) for sep in (";", "\t", "|")):
        issues.append(Issue(code="possible_wrong_delimiter", severity="warning", certainty="possible", message="The file has one column whose name contains a delimiter (; | or tab). It may have been parsed with the wrong separator.", action="Re-export with commas, or check the file."))
    if ws.empty_rows_dropped:
        issues.append(Issue(code="empty_rows_removed", severity="info", certainty="confirmed", message=f"{ws.empty_rows_dropped:,} completely empty row(s) in the file were skipped on load."))
    for c in columns:
        issues.extend(c.issues)
    return issues


def build_overview(ws: Workspace, columns: list[ColumnReadiness], issues: list[Issue], *, filename: str, file_type: str, size: int, original_rows: int,
                   original_columns: int, quality: float | None, applied: int, decisions: dict[str, str]) -> Overview:
    n, m = ws.typed.shape
    cells = n * m
    missing = sum(c.missing_count for c in columns)
    mismatch = sum(1 for c in columns if c.recommendation is not None and c.recommendation.kind in CONVERT_KINDS and c.status == "needs_action")
    return Overview(
        filename=filename, file_type=file_type, file_size_bytes=size, rows=n, columns=m, original_rows=original_rows, original_columns=original_columns,
        duplicate_rows=int(ws.typed.duplicated().sum()) if n else 0, missing_cells=missing, missing_pct=round(100.0 * missing / cells, 2) if cells else 0.0,
        marker_like_cells=sum(c.counts.marker for c in columns), columns_with_type_mismatch=mismatch, issue_count=len([i for i in issues if i.severity != "info"]),
        quality_score=quality, transformations_applied=applied,
    )


def marker_masks(ws: Workspace, column: str):  # used by the paged row view
    return classify(ws.raw[column])
