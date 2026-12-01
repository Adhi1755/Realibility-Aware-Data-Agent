"""Data-readiness orchestration: build reports, preview/apply/undo/reset transformations, keep the stored profile in sync."""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import ConflictError, DatasetFileMissingError, DatasetTooLargeError, InvalidTransformError, NotFoundError
from app.core.logging import get_logger
from app.models import Dataset, DatasetProfile, DatasetTransformation
from app.readiness import transforms as T
from app.readiness.cells import classify
from app.readiness.evaluate import evaluate
from app.readiness.profile import CONVERT_KINDS, build_columns, build_overview, dataset_issues
from app.readiness.workspace import Workspace, load_workspace, specs_fingerprint
from app.schemas.readiness import (
    ApplyResult,
    BulkApplyResult,
    ColumnReadiness,
    InspectRows,
    ReadinessReport,
    RowsPage,
    TaskSpec,
    TransformationRead,
    TransformPreview,
)
from app.services.dataset_service import DatasetService
from app.services.file_storage import FileStorage
from app.services.profiling import profile_dataframe

logger = get_logger(__name__)
INSPECT_LIMIT = 50


class ReadinessService:
    def __init__(self, session: AsyncSession, datasets: DatasetService, storage: FileStorage, settings: Settings) -> None:
        self.session, self.datasets, self.storage, self.settings = session, datasets, storage, settings

    # ------------------------------------------------------------------ workspaces
    async def _original(self, dataset: Dataset) -> Workspace:
        path = self.storage.path_for(dataset.stored_filename)
        if not path.is_file():
            raise DatasetFileMissingError("The stored dataset file is missing.")
        ws = await asyncio.to_thread(load_workspace, path, dataset.file_type)
        if len(ws.typed) > self.settings.readiness_max_rows:
            raise DatasetTooLargeError(f"This dataset has {len(ws.typed):,} rows; interactive data readiness supports up to {self.settings.readiness_max_rows:,}.")
        return ws

    async def _working(self, dataset: Dataset) -> tuple[Workspace, Workspace]:
        """(original, working). The original frame is never mutated by transformations (they work on copies)."""
        original = await self._original(dataset)
        specs = list(dataset.working_specs or [])
        working = await asyncio.to_thread(T.replay, original.copy(), specs) if specs else original.copy()
        return original, working

    async def _history(self, dataset_id: uuid.UUID, include_undone: bool = True) -> list[DatasetTransformation]:
        q = select(DatasetTransformation).where(DatasetTransformation.dataset_id == dataset_id).order_by(DatasetTransformation.sequence)
        rows = list((await self.session.scalars(q)).all())
        return rows if include_undone else [r for r in rows if r.status == "applied"]

    @staticmethod
    def _read(t: DatasetTransformation) -> TransformationRead:
        return TransformationRead.model_validate(t)

    # ------------------------------------------------------------------ reporting
    def _build(self, dataset: Dataset, original: Workspace, working: Workspace, history: list[DatasetTransformation], task: TaskSpec | None) -> ReadinessReport:
        specs = list(dataset.working_specs or [])
        decisions = dict(dataset.readiness_decisions or {})
        columns = build_columns(working, specs, decisions)
        issues = dataset_issues(working, columns)
        readiness = evaluate(working, columns, issues, task)
        quality = dataset.profile.quality_score if dataset.profile else None
        overview = build_overview(working, columns, issues, filename=dataset.original_filename, file_type=dataset.file_type, size=dataset.file_size_bytes,
                                  original_rows=len(original.typed), original_columns=original.typed.shape[1], quality=quality, applied=len(specs), decisions=decisions)
        return ReadinessReport(dataset_id=dataset.id, working_fingerprint=dataset.working_fingerprint, overview=overview, columns=columns, issues=issues,
                               readiness=readiness, history=[self._read(h) for h in history])

    async def report(self, dataset_id: uuid.UUID, task: TaskSpec | None = None) -> ReadinessReport:
        dataset = await self.datasets.get_dataset(dataset_id)
        original, working = await self._working(dataset)
        history = await self._history(dataset_id)
        return await asyncio.to_thread(self._build, dataset, original, working, history, task)

    # ------------------------------------------------------------------ mutations
    async def preview(self, dataset_id: uuid.UUID, spec: Any) -> TransformPreview:
        dataset = await self.datasets.get_dataset(dataset_id)
        _, working = await self._working(dataset)
        return await asyncio.to_thread(T.preview, working, spec)

    async def _commit_specs(self, dataset: Dataset, new_ws: Workspace, specs: list[dict[str, Any]]) -> None:
        dataset.working_specs = specs
        dataset.working_fingerprint = specs_fingerprint(dataset.content_sha256, specs) if specs else None
        await self._refresh_profile(dataset, new_ws.typed)

    async def _refresh_profile(self, dataset: Dataset, typed: pd.DataFrame) -> None:
        profile = await asyncio.to_thread(profile_dataframe, typed)
        dataset.row_count, dataset.column_count = profile.row_count, profile.column_count
        row = await self.session.scalar(select(DatasetProfile).where(DatasetProfile.dataset_id == dataset.id))
        values = dict(
            row_count=profile.row_count, column_count=profile.column_count, duplicate_row_count=profile.duplicate_row_count, duplicate_row_pct=profile.duplicate_row_pct,
            missing_cell_count=profile.missing_cell_count, missing_cell_pct=profile.missing_cell_pct, quality_score=profile.quality_score,
            quality_breakdown=profile.quality_breakdown.model_dump(mode="json"), columns=[c.model_dump(mode="json") for c in profile.columns],
        )
        if row is None:
            self.session.add(DatasetProfile(dataset_id=dataset.id, **values))
        else:
            for k, v in values.items():
                setattr(row, k, v)

    async def apply(self, dataset_id: uuid.UUID, spec: Any, source: str = "manual") -> ApplyResult:
        dataset = await self.datasets.get_dataset(dataset_id)
        original, working = await self._working(dataset)
        new_ws, report = await asyncio.to_thread(T.apply, working, spec)
        entry = await self._record(dataset, spec, report, source)
        specs = list(dataset.working_specs or []) + [spec.model_dump(mode="json")]
        await self._commit_specs(dataset, new_ws, specs)
        try:
            await self.session.commit()
        except IntegrityError as exc:  # two concurrent changes picked the same sequence number
            await self.session.rollback()
            raise ConflictError("The dataset was changed by another request. Reload and try again.") from exc
        logger.info("transformation_applied", extra={"dataset_id": str(dataset_id), "kind": report["kind"], "affected": report["affected_values"], "failed": report["failed"]})
        history = await self._history(dataset_id)
        full = await asyncio.to_thread(self._build, dataset, original, new_ws, history, None)
        return ApplyResult(transformation=self._read(entry), report=full)

    async def _record(self, dataset: Dataset, spec: Any, report: dict[str, Any], source: str) -> DatasetTransformation:
        nxt = (await self.session.scalar(select(func.max(DatasetTransformation.sequence)).where(DatasetTransformation.dataset_id == dataset.id))) or 0
        entry = DatasetTransformation(dataset_id=dataset.id, sequence=nxt + 1, kind=report["kind"], columns=report["columns"], spec=spec.model_dump(mode="json"),
                                      report=report, status="applied", source=source)
        self.session.add(entry)
        return entry

    async def apply_safe(self, dataset_id: uuid.UUID) -> BulkApplyResult:
        """Apply every HIGH-confidence, lossless recommendation (no failed values, no ambiguity). Others are listed as skipped."""
        dataset = await self.datasets.get_dataset(dataset_id)
        original, working = await self._working(dataset)
        columns = await asyncio.to_thread(build_columns, working, list(dataset.working_specs or []), dict(dataset.readiness_decisions or {}))
        applied: list[DatasetTransformation] = []
        skipped: list[dict[str, str]] = []
        specs = list(dataset.working_specs or [])
        ws = working
        for c in columns:
            r = c.recommendation
            if r is None or c.status != "needs_action" or r.kind not in CONVERT_KINDS:
                continue
            if not r.safe_to_bulk_apply:
                skipped.append({"column": c.name, "reason": f"{r.confidence.value} confidence or values need review"})
                continue
            spec = T.parse_spec(r.spec)
            try:
                ws, report = await asyncio.to_thread(T.apply, ws, spec)
            except Exception as exc:  # a safe recommendation that fails is reported, never forced
                skipped.append({"column": c.name, "reason": getattr(exc, "message", str(exc))[:200]})
                continue
            applied.append(await self._record(dataset, spec, report, "bulk_safe"))
            specs.append(spec.model_dump(mode="json"))
        if applied:
            await self._commit_specs(dataset, ws, specs)
            await self.session.commit()
        history = await self._history(dataset_id)
        full = await asyncio.to_thread(self._build, dataset, original, ws, history, None)
        return BulkApplyResult(applied=[self._read(a) for a in applied], skipped=skipped, report=full)

    async def undo(self, dataset_id: uuid.UUID) -> ReadinessReport:
        dataset = await self.datasets.get_dataset(dataset_id)
        applied = await self._history(dataset_id, include_undone=False)
        if not applied:
            raise NotFoundError("There is no transformation to undo.")
        applied[-1].status, applied[-1].undone_at = "undone", datetime.now(timezone.utc)
        specs = list(dataset.working_specs or [])[:-1]
        original = await self._original(dataset)
        ws = await asyncio.to_thread(T.replay, original.copy(), specs) if specs else original.copy()
        await self._commit_specs(dataset, ws, specs)
        await self.session.commit()
        history = await self._history(dataset_id)
        return await asyncio.to_thread(self._build, dataset, original, ws, history, None)

    async def reset(self, dataset_id: uuid.UUID) -> ReadinessReport:
        """Back to the original uploaded data. The upload itself is never modified; history is kept as an audit trail."""
        dataset = await self.datasets.get_dataset(dataset_id)
        now = datetime.now(timezone.utc)
        for h in await self._history(dataset_id, include_undone=False):
            h.status, h.undone_at = "undone", now
        dataset.readiness_decisions = {}
        original = await self._original(dataset)
        await self._commit_specs(dataset, original, [])
        await self.session.commit()
        history = await self._history(dataset_id)
        return await asyncio.to_thread(self._build, dataset, original, original.copy(), history, None)

    async def decide(self, dataset_id: uuid.UUID, column: str, decision: str) -> ReadinessReport:
        dataset = await self.datasets.get_dataset(dataset_id)
        original, working = await self._working(dataset)
        if column not in working.typed.columns:
            raise InvalidTransformError(f"Unknown column '{column}'.")
        d = dict(dataset.readiness_decisions or {})
        if decision == "clear":
            d.pop(column, None)
        else:
            d[column] = "ignored" if decision == "ignore" else "kept_original"
        dataset.readiness_decisions = d
        await self.session.commit()
        history = await self._history(dataset_id)
        return await asyncio.to_thread(self._build, dataset, original, working, history, None)

    async def rerun(self, dataset_id: uuid.UUID, task: TaskSpec | None = None) -> ReadinessReport:
        """Re-profile the current working dataset from the original file and refresh the stored profile."""
        dataset = await self.datasets.get_dataset(dataset_id)
        original, working = await self._working(dataset)
        await self._refresh_profile(dataset, working.typed)
        await self.session.commit()
        history = await self._history(dataset_id)
        return await asyncio.to_thread(self._build, dataset, original, working, history, task)

    # ------------------------------------------------------------------ data views
    async def rows(self, dataset_id: uuid.UUID, view: str, page: int, page_size: int) -> RowsPage:
        dataset = await self.datasets.get_dataset(dataset_id)
        original, working = await self._working(dataset)
        ws = original if view == "original" else working
        total = len(ws.typed)
        lo, hi = (page - 1) * page_size, min(total, page * page_size)
        cols = [str(c) for c in ws.typed.columns]
        frame = ws.raw if view == "original" else ws.typed
        window = frame.iloc[lo:hi]
        rows: list[list[str | None]] = []
        flags: list[list[str]] = []
        masks = {c: classify(ws.raw[c].iloc[lo:hi]) for c in cols}
        for r in range(len(window)):
            row, fl = [], []
            for c in cols:
                v = window[c].iloc[r]
                null = v is None or (not isinstance(v, str) and pd.isna(v))
                row.append(None if null else (str(v) if view == "original" else _fmt(v)))
                m = masks[c]
                fl.append("null" if m.null.iloc[r] else "empty" if m.empty.iloc[r] else "whitespace" if m.whitespace.iloc[r] else "marker" if m.marker.iloc[r] else "")
            rows.append(row)
            flags.append(fl)
        return RowsPage(view=view, columns=cols, rows=rows, flags=flags, page=page, page_size=page_size, total_rows=total)  # type: ignore[arg-type]

    async def inspect(self, dataset_id: uuid.UUID, kind: str, column: str | None, method: str, threshold: float | None) -> InspectRows:
        dataset = await self.datasets.get_dataset(dataset_id)
        _, working = await self._working(dataset)
        df = working.typed
        cols = [str(c) for c in df.columns]
        if kind == "duplicates":
            mask = df.duplicated(keep=False)
            detail = "Rows that appear more than once (every copy is shown). Duplicates can be legitimate repeated events."
        else:
            if column not in df.columns:
                raise InvalidTransformError("Choose an existing numeric column.")
            s = df[column]
            if not (pd.api.types.is_numeric_dtype(s.dtype) and not pd.api.types.is_bool_dtype(s.dtype)):
                raise InvalidTransformError("Outlier detection needs a numeric column.")
            lo, hi = T.outlier_bounds(s.astype(float), method, threshold)
            mask = (s < lo) | (s > hi)
            detail = f"{method.upper()} bounds: [{lo:.4g}, {hi:.4g}]. A value outside the bounds is unusual, not necessarily wrong."
        idx = np.flatnonzero(mask.to_numpy())
        shown = idx[:INSPECT_LIMIT]
        rows = [[None if (v is None or (not isinstance(v, str) and pd.isna(v))) else _fmt(v) for v in df.iloc[i].tolist()] for i in shown]
        return InspectRows(kind=kind, column=column, method=method if kind == "outliers" else None, columns=cols, rows=rows, row_numbers=[int(i) + 1 for i in shown],
                           total_flagged=int(mask.sum()), detail=detail)  # type: ignore[arg-type]

    async def history(self, dataset_id: uuid.UUID) -> list[TransformationRead]:
        await self.datasets.get_dataset(dataset_id)
        return [self._read(h) for h in await self._history(dataset_id)]

    # ------------------------------------------------------------------ research record
    async def research_record(self, dataset_id: uuid.UUID) -> dict[str, Any]:
        """Reproducible evidence of what the pipeline detected, recommended, and what the user decided (for evaluation)."""
        dataset = await self.datasets.get_dataset(dataset_id)
        original, working = await self._working(dataset)
        history = await self._history(dataset_id)
        applied = [h for h in history if h.status == "applied"]
        cols0 = await asyncio.to_thread(build_columns, original, [], {})
        cols1 = await asyncio.to_thread(build_columns, working, list(dataset.working_specs or []), dict(dataset.readiness_decisions or {}))
        decisions = dict(dataset.readiness_decisions or {})
        recs = []
        for c in cols0:
            r = c.recommendation
            if r is None:
                continue
            match = [h for h in applied if c.name in h.columns and h.kind == r.kind.value]
            recommended = T.parse_spec(r.spec).model_dump(mode="json")
            state = ("accepted" if any(h.spec == recommended for h in match) else "accepted_modified" if match
                     else "rejected" if decisions.get(c.name) in ("ignored", "kept_original") else "pending")
            recs.append({"column": c.name, "kind": r.kind.value, "confidence": r.confidence.value, "decision": state, "reasons": r.reasons})
        conv = [{"column": h.columns[0] if h.columns else None, "kind": h.kind, "converted": h.report.get("converted", 0), "failed": h.report.get("failed", 0), "new_missing": h.report.get("new_missing", 0),
                 "success_rate": round(h.report.get("converted", 0) / max(1, h.report.get("converted", 0) + h.report.get("failed", 0)), 4)} for h in applied if h.kind.startswith("convert_")]
        ok, bad = sum(c["converted"] for c in conv), sum(c["failed"] for c in conv)
        q0, q1 = profile_dataframe(original.typed), profile_dataframe(working.typed)
        report = await asyncio.to_thread(self._build, dataset, original, working, history, None)
        return {
            "dataset_id": str(dataset.id), "original_sha256": dataset.content_sha256, "working_fingerprint": dataset.working_fingerprint,
            "original_columns": [{"name": c.name, "storage_type": c.storage_type, "inferred_type": c.inferred_type, "semantic_type": c.semantic_type} for c in cols0],
            "final_columns": [{"name": c.name, "storage_type": c.storage_type, "inferred_type": c.inferred_type, "semantic_type": c.semantic_type} for c in cols1],
            "detected_type_mismatches": [r for r in recs if r["kind"].startswith("convert_")],
            "recommendations": recs, "conversions": conv,
            "conversion_success_rate": round(ok / (ok + bad), 4) if (ok + bad) else None,
            "quality_before": {"score": q0.quality_score, "missing_pct": q0.missing_cell_pct, "duplicate_rows": q0.duplicate_row_count, "rows": q0.row_count},
            "quality_after": {"score": q1.quality_score, "missing_pct": q1.missing_cell_pct, "duplicate_rows": q1.duplicate_row_count, "rows": q1.row_count},
            "remaining_warnings": [c.message for c in report.readiness.checks if c.level in ("review", "blocking")],
            "readiness_status": report.readiness.status.value,
            "note": "Profiling improvements do not by themselves show better analysis; compare downstream results against reference answers (see docs/READINESS_EVALUATION.md).",
        }


def _fmt(v: Any) -> str:
    if isinstance(v, (float, np.floating)):
        return str(int(v)) if float(v).is_integer() and abs(v) < 1e15 else f"{float(v):.10g}"
    if isinstance(v, pd.Timestamp):
        return v.isoformat(sep=" ").replace(" 00:00:00", "")
    return str(v)[:200]
