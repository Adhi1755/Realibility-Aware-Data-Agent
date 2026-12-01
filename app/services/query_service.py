"""Verified structured queries: interpret → validate → execute → verify → persist, plus reruns."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import AppError, NotFoundError
from app.core.logging import get_logger
from app.engine.intent import build_schema_view, interpret
from app.engine.pipeline import environment, run_pipeline
from app.engine.plan import ENGINE_VERSION, InterpretationStatus, Operation, QueryPlan
from app.engine.provenance import build_graph
from app.engine.typing_ import infer_types
from app.engine.validator import validate_plan
from app.models import Dataset, QueryExecution
from app.schemas.query import (
    AskResponse,
    AskRoute,
    ExecutionRead,
    ProvenanceGraph,
    ReproductionMode,
    QueryRerunResponse,
)
from app.readiness.working import load_working_dataframe
from app.services.dataset_service import DatasetService
from app.services.file_storage import FileStorage
from app.services.llm import LLMClient

logger = get_logger(__name__)


class QueryTimeoutError(AppError):
    status_code = 504
    code = "query_timeout"


class QueryService:
    def __init__(self, session: AsyncSession, datasets: DatasetService, storage: FileStorage, llm: LLMClient | None, settings: Settings) -> None:
        self.session, self.datasets, self.storage, self.llm, self.settings = session, datasets, storage, llm, settings

    # ------------------------------------------------------------------ data access
    async def _load(self, dataset: Dataset):
        """Load the dataset file and make sure its fingerprint is recorded. Returns (df, fingerprint) or (None, None) if the file is gone."""
        fingerprint = await asyncio.to_thread(self.storage.sha256, dataset.stored_filename)
        if fingerprint is None:
            return None, None
        if dataset.content_sha256 is None:  # legacy row created before fingerprints existed
            dataset.content_sha256 = fingerprint
            await self.session.commit()
        df = await asyncio.to_thread(load_working_dataframe, self.storage.path_for(dataset.stored_filename), dataset.file_type, list(dataset.working_specs or []))
        return df, fingerprint

    def _dataset_ref(self, dataset: Dataset, fingerprint: str) -> dict[str, Any]:
        return {"id": str(dataset.id), "filename": dataset.original_filename, "fingerprint": fingerprint,
                "version": 1, "row_count": dataset.row_count, "column_count": dataset.column_count}

    async def _run(self, df, plan: QueryPlan, dataset_ref: dict, question: str, interpreter: dict, types) -> dict[str, Any]:
        try:
            return await asyncio.wait_for(
                asyncio.to_thread(run_pipeline, df, plan, dataset=dataset_ref, question=question, interpreter=interpreter, types=types),
                timeout=self.settings.query_timeout_seconds,
            )
        except asyncio.TimeoutError as exc:
            raise QueryTimeoutError(f"The calculation exceeded {self.settings.query_timeout_seconds:g} seconds and was stopped.") from exc

    async def _save(self, dataset_id: uuid.UUID, record: dict[str, Any], *, rerun_of: uuid.UUID | None = None,
                    reproduction: dict | None = None) -> QueryExecution:
        row = QueryExecution(
            dataset_id=dataset_id, dataset_fingerprint=record.get("dataset", {}).get("fingerprint"), question=record["question"],
            status=record["status"], engine_version=record.get("engine_version", ENGINE_VERSION), record=record,
            rerun_of_id=rerun_of, reproduction=reproduction,
        )
        self.session.add(row)
        await self.session.commit()
        return row

    # ------------------------------------------------------------------ public operations
    async def ask(self, dataset_id: uuid.UUID, question: str) -> AskResponse:
        dataset = await self.datasets.get_dataset(dataset_id)
        df, fingerprint = await self._load(dataset)
        if df is None:
            raise NotFoundError("The dataset file is no longer available on the server.")
        types = infer_types(df)
        schema = build_schema_view(df, types)
        interp, interpreter = await interpret(question, schema, self.llm)
        ref = self._dataset_ref(dataset, fingerprint)

        if interp.status is InterpretationStatus.INFERENTIAL:
            return AskResponse(route=AskRoute.INFERENTIAL, message=interp.message, interpreter=interpreter)
        if interp.status is not InterpretationStatus.OK or interp.plan is None:
            unsupported = interp.status is InterpretationStatus.UNSUPPORTED
            record = {
                "record_version": 1, "engine_version": ENGINE_VERSION, "environment": environment(), "question": question,
                "interpreter": interpreter, "dataset": ref, "plan": None, "status": "unsupported",
                "columns_used": [], "steps": [], "accounting": None, "method": None, "result": None, "limitations": [],
                "validation": {"status": "unsupported", "checks": [], "plan_issues": []},
                "explanation": {"text": interp.message, "source": "interpreter", "verified": True, "rejected": []},
                "clarification_needed": not unsupported,
            }
            row = await self._save(dataset_id, record)
            return AskResponse(route=AskRoute.CLARIFY, message=interp.message, interpreter=interpreter, execution=ExecutionRead.model_validate(row))

        record = await self._run(df, interp.plan, ref, question, interpreter, types)
        if interp.message:
            record["interpreter"] = {**interpreter, "note": interp.message}
        row = await self._save(dataset_id, record)
        followups = []
        if interp.explain and record["status"] in ("verified", "verified_with_limitations"):
            followups = [await self._explain(dataset_id, df, types, ref, interp.plan, record, row.id)]
        logger.info("query_executed", extra={"dataset_id": str(dataset_id), "execution_id": str(row.id), "status": row.status, "operation": interp.plan.operation.value})
        return AskResponse(route=AskRoute.QUERY, message=interp.message, interpreter=record["interpreter"], execution=ExecutionRead.model_validate(row),
                           followups=[ExecutionRead.model_validate(f) for f in followups])

    async def _explain(self, dataset_id: uuid.UUID, df, types, ref: dict, plan: QueryPlan, primary: dict[str, Any], primary_id: uuid.UUID) -> QueryExecution:
        """The “why”: compare the winning group of a verified ranking with all the other groups (associations, multiple-comparison corrected)."""
        extra = (primary.get("result") or {}).get("extra", {})
        desc = plan.sort != "asc"
        winner = (extra.get("highest") if desc else extra.get("lowest")) or {}
        group = str(winner.get("group", ""))
        compare = QueryPlan(operation=Operation.COMPARE_GROUP, group_by=plan.group_by, group_value=group, metric=plan.metric, filters=plan.filters)
        question = f"Why is {plan.metric} {'highest' if desc else 'lowest'} in {group}?"
        record = await self._run(df, compare, ref, question, {"source": "derived", "of": str(primary_id)}, types)
        return await self._save(dataset_id, record)

    async def execute_direct(self, dataset_id: uuid.UUID, plan: QueryPlan, question: str) -> QueryExecution:
        dataset = await self.datasets.get_dataset(dataset_id)
        df, fingerprint = await self._load(dataset)
        if df is None:
            raise NotFoundError("The dataset file is no longer available on the server.")
        types = infer_types(df)
        record = await self._run(df, plan, self._dataset_ref(dataset, fingerprint), question, {"source": "direct_plan"}, types)
        return await self._save(dataset_id, record)

    async def get(self, execution_id: uuid.UUID) -> QueryExecution:
        row = await self.session.get(QueryExecution, execution_id)
        if row is None:
            raise NotFoundError(f"Execution {execution_id} not found.")
        return row

    async def list_for_dataset(self, dataset_id: uuid.UUID, limit: int, offset: int) -> tuple[list[QueryExecution], int]:
        await self.datasets.get_dataset(dataset_id)
        total = await self.session.scalar(select(func.count()).select_from(QueryExecution).where(QueryExecution.dataset_id == dataset_id)) or 0
        rows = await self.session.scalars(
            select(QueryExecution).where(QueryExecution.dataset_id == dataset_id)
            .order_by(QueryExecution.created_at.desc(), QueryExecution.id).limit(limit).offset(offset)
        )
        return list(rows), total

    async def graph(self, execution_id: uuid.UUID) -> ProvenanceGraph:
        row = await self.get(execution_id)
        return ProvenanceGraph(execution_id=row.id, **build_graph(row.record))

    async def rerun(self, execution_id: uuid.UUID, against_dataset_id: uuid.UUID | None = None) -> QueryRerunResponse:
        original = await self.get(execution_id)
        rec = original.record
        env_now = environment()["engine"]
        base = dict(fingerprint_original=original.dataset_fingerprint, engine_version_original=original.engine_version, engine_version_current=env_now)
        if rec.get("plan") is None:
            return QueryRerunResponse(mode=ReproductionMode.NOT_REPRODUCIBLE, reproduced=None, fingerprint_current=None,
                                 reason="The original question produced no executable plan, so there is nothing to rerun.", **base)
        plan = QueryPlan.model_validate(rec["plan"])
        target = await self.datasets.get_dataset(against_dataset_id or original.dataset_id)
        df, fingerprint = await self._load(target)
        if df is None:
            return QueryRerunResponse(mode=ReproductionMode.NOT_REPRODUCIBLE, reproduced=None, fingerprint_current=None,
                                 reason="The source data file is no longer available, so the analysis cannot be re-executed. The stored record is still readable.", **base)
        same_data = fingerprint == original.dataset_fingerprint
        types = infer_types(df)
        question = rec.get("question", "")
        interpreter = {"source": "rerun", "of": str(original.id)}
        if (issues := validate_plan(plan, types)):
            new = await self._run(df, plan, self._dataset_ref(target, fingerprint), question, interpreter, types)  # records unsupported honestly
            reason = "The stored plan no longer fits this dataset: " + "; ".join(i.message for i in issues)
        else:
            new = await self._run(df, plan, self._dataset_ref(target, fingerprint), question, interpreter, types)
            reason = ""
        old_digest, new_digest = rec.get("result_digest"), new.get("result_digest")
        if same_data:
            mode = ReproductionMode.REPRODUCTION
            reproduced = old_digest is not None and old_digest == new_digest
            if reproduced:
                reason = "Same dataset fingerprint and the recomputed result is identical to the original."
            else:
                reason = reason or ("Same dataset fingerprint but the result differs." + (
                    f" The engine version changed ({original.engine_version} → {env_now}), which may explain it." if original.engine_version != env_now else
                    " This should not happen for a deterministic engine; treat the original record with caution."))
        else:
            mode, reproduced = ReproductionMode.RERUN_ON_DIFFERENT_DATA, None
            reason = reason or "The dataset content differs from the original (different fingerprint). This is a new result on new data, not a reproduction; differences are expected."
        outcome = dict(mode=mode.value, reproduced=reproduced, reason=reason)
        row = await self._save(target.id, new, rerun_of=original.id, reproduction=outcome)
        def headline(r: dict[str, Any]) -> Any:
            res = r.get("result") or {}
            return (res.get("headline") or {}).get("value")
        return QueryRerunResponse(mode=mode, reproduced=reproduced, reason=reason, fingerprint_current=fingerprint,
                             original_value=headline(rec), new_value=headline(new), execution=ExecutionRead.model_validate(row),
                             **base)
