"""End-to-end RADA workflow orchestration (background job).

planning -> primary analysis -> specification generation -> multiverse -> audit -> reliability report

The orchestrator only sequences existing services (AnalysisService, MultiverseService, AuditService,
ReliabilityService) and records state in `analysis_jobs`. All coordination goes through PostgreSQL, so
the in-process dispatcher can later be replaced by a task queue without touching this logic.
"""

import asyncio
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any, Protocol

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.exceptions import AppError
from app.core.logging import get_logger
from app.models import Analysis, AnalysisJob, Dataset, ReliabilityReportRecord
from app.schemas.analysis import AnalysisPlan, AnalysisResult, AnalysisStatus, MultiverseStatus
from app.schemas.audit import AuditRequest
from app.schemas.multiverse import MultiverseConfig
from app.schemas.reliability import ReliabilityConfig
from app.schemas.report import DatasetSummary, FinalReport
from app.schemas.workflow import WORKFLOW_STEPS, StepStatus, WorkflowState
from app.services.analysis_planner import AnalysisPlanner
from app.services.analysis_service import AnalysisService
from app.services.audit_service import AuditService
from app.services.auditor import MethodologicalAuditor
from app.services.dataset_service import DatasetService
from app.services.dispatcher import RunDispatcher
from app.services.file_storage import FileStorage
from app.services.llm import LLMClient
from app.services.multiverse_service import MultiverseService
from app.services.reliability_service import ReliabilityService, config_from_settings
from app.services.report_builder import build_final_report
from app.services.reproducibility import (
    compare_reports,
    environment_info,
    settings_snapshot,
    sha256_file,
    sha256_json,
    specification_set_hash,
)
from app.services.workflow_progress import new_steps

logger = get_logger(__name__)


def _now() -> datetime:
    return datetime.now(timezone.utc)


class _Cancelled(Exception):
    pass


class WorkflowDispatcher(Protocol):
    """Seam for a future task queue: enqueue `job_id`, have a worker call `WorkflowOrchestrator.execute(job_id)`."""

    async def submit(self, job_id: uuid.UUID, *, wait: bool = False) -> None: ...

    async def shutdown(self) -> None: ...


class WorkflowOrchestrator:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        storage: FileStorage,
        planner_llm: LLMClient,
        auditor_llm: LLMClient,
        multiverse_dispatcher: RunDispatcher,
        settings: Settings,
        poll_interval: float = 0.2,
        audit_compute: Callable[..., AnalysisResult] | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.storage = storage
        self.planner_llm = planner_llm
        self.auditor_llm = auditor_llm
        self.multiverse_dispatcher = multiverse_dispatcher
        self.settings = settings
        self.poll_interval = poll_interval
        self.audit_compute = audit_compute

    # ------------------------------------------------------------------ entry point
    async def execute(self, job_id: uuid.UUID) -> None:
        try:
            await self._execute(job_id)
        except asyncio.CancelledError:
            await self._finish(job_id, WorkflowState.CANCELLED, error=("shutdown", "The server shut down during the workflow."))
            raise
        except _Cancelled:
            await self._finish(job_id, WorkflowState.CANCELLED)
        except AppError as exc:
            detail_code = exc.details.get("code") if isinstance(exc.details, dict) else None
            await self._finish(job_id, WorkflowState.FAILED, error=(detail_code or exc.code, exc.message))
        except Exception as exc:
            logger.exception("workflow_crashed", extra={"job_id": str(job_id)})
            await self._finish(job_id, WorkflowState.FAILED, error=("internal_error", f"Unexpected {type(exc).__name__}."))

    # ------------------------------------------------------------------ job bookkeeping
    async def _load_job(self, job_id: uuid.UUID) -> AnalysisJob:
        async with self.session_factory() as s:
            job = await s.get(AnalysisJob, job_id)
            assert job is not None, f"job {job_id} vanished"
            s.expunge(job)
            return job

    async def _set(self, job_id: uuid.UUID, **values: Any) -> None:
        async with self.session_factory() as s:
            await s.execute(update(AnalysisJob).where(AnalysisJob.id == job_id).values(**values))
            await s.commit()

    async def _cancel_requested(self, job_id: uuid.UUID) -> bool:
        async with self.session_factory() as s:
            return bool(await s.scalar(select(AnalysisJob.cancel_requested).where(AnalysisJob.id == job_id)))

    async def _begin_step(self, job_id: uuid.UUID, steps: dict, step: WorkflowState) -> None:
        if await self._cancel_requested(job_id):
            raise _Cancelled
        steps[step.value] = {"status": StepStatus.RUNNING.value, "started_at": _now().isoformat()}
        await self._set(job_id, state=step, steps=steps)
        logger.info("workflow_step_started", extra={"job_id": str(job_id), "step": step.value})

    async def _end_step(
        self, job_id: uuid.UUID, steps: dict, step: WorkflowState, status: StepStatus = StepStatus.COMPLETED, detail: str | None = None
    ) -> None:
        rec = steps[step.value]
        rec.update(status=status.value, finished_at=_now().isoformat(), detail=detail)
        rec.setdefault("started_at", rec["finished_at"])
        await self._set(job_id, steps=steps)
        logger.info("workflow_step_finished", extra={"job_id": str(job_id), "step": step.value, "status": status.value})

    async def _finish(self, job_id: uuid.UUID, state: WorkflowState, error: tuple[str, str] | None = None) -> None:
        try:
            job = await self._load_job(job_id)
            steps = dict(job.steps)
            for name, rec in steps.items():  # close whatever was in flight
                if rec.get("status") == StepStatus.RUNNING.value:
                    rec.update(
                        status=(StepStatus.FAILED if state is WorkflowState.FAILED else StepStatus.CANCELLED).value,
                        finished_at=_now().isoformat(),
                    )
            values: dict[str, Any] = {"state": state, "steps": steps, "finished_at": _now()}
            if error:
                values.update(error_code=error[0], error_message=error[1][:2000])
            await self._set(job_id, **values)
            logger.info("workflow_finished", extra={"job_id": str(job_id), "state": state.value, "error_code": error[0] if error else None})
        except Exception:
            logger.exception("workflow_finish_failed", extra={"job_id": str(job_id)})

    # ------------------------------------------------------------------ the workflow
    async def _execute(self, job_id: uuid.UUID) -> None:
        job = await self._load_job(job_id)
        analysis_id, cfg = job.analysis_id, job.config
        log = {"job_id": str(job_id), "analysis_id": str(analysis_id)}
        steps = new_steps()
        await self._set(job_id, state=WorkflowState.PLANNING, steps=steps, started_at=_now())
        logger.info("workflow_started", extra={**log, "kind": job.kind})

        previous = await self._latest_report(analysis_id) if job.kind == "rerun" else None
        repro = await self._base_reproducibility(job, analysis_id)
        await self._set(job_id, reproducibility=repro)

        # 1-2. planning + primary analysis (skipped when already done)
        analysis = await self._analysis(analysis_id)
        have_plan = analysis.plan is not None and (job.kind == "run" or cfg.get("reuse_plan", True))
        await self._begin_step(job_id, steps, WorkflowState.PLANNING)
        if have_plan:
            await self._end_step(job_id, steps, WorkflowState.PLANNING, StepStatus.SKIPPED, "Existing plan reused.")
        else:
            async with self.session_factory() as s:
                plan = await self._analysis_service(s).plan(analysis_id)
            await self._end_step(job_id, steps, WorkflowState.PLANNING, detail=f"{plan.method.value} on '{plan.target_variable}'")

        await self._begin_step(job_id, steps, WorkflowState.PRIMARY_ANALYSIS)
        analysis = await self._analysis(analysis_id)
        if job.kind == "run" and analysis.status == AnalysisStatus.COMPLETED and analysis.result is not None:
            await self._end_step(job_id, steps, WorkflowState.PRIMARY_ANALYSIS, StepStatus.SKIPPED, "Primary result already available.")
        else:
            async with self.session_factory() as s:
                await self._analysis_service(s).execute_primary(analysis_id)
            await self._end_step(job_id, steps, WorkflowState.PRIMARY_ANALYSIS)

        # 3. generate specifications (queues the runs) and 4. run the multiverse
        mv_cfg = MultiverseConfig.model_validate({**cfg.get("multiverse", {}), "wait": False, "replace": True})
        await self._begin_step(job_id, steps, WorkflowState.GENERATING_SPECIFICATIONS)
        async with self.session_factory() as s:
            started = await MultiverseService(s, self.multiverse_dispatcher, self.settings).start(analysis_id, mv_cfg)
        g = started.generation
        await self._end_step(
            job_id, steps, WorkflowState.GENERATING_SPECIFICATIONS,
            detail=f"{g.selected} of {g.candidates} candidate specifications selected.",
        )  # fmt: skip

        await self._begin_step(job_id, steps, WorkflowState.RUNNING_MULTIVERSE)
        await self._await_multiverse(job_id, analysis_id)
        await self._end_step(job_id, steps, WorkflowState.RUNNING_MULTIVERSE)

        # 5. audit
        await self._begin_step(job_id, steps, WorkflowState.AUDITING)
        async with self.session_factory() as s:
            audit_svc = AuditService(
                s, self.storage, MethodologicalAuditor(self.auditor_llm), self.settings,
                **({"compute": self.audit_compute} if self.audit_compute else {}),
            )  # fmt: skip
            progress_lock = asyncio.Lock()

            async def audit_progress(done: int, total: int) -> None:
                async with progress_lock:  # serialised so the stored counter only ever moves forward
                    steps[WorkflowState.AUDITING.value].update(done=done, total=total)
                    await self._set(job_id, steps=steps)

            summary = await audit_svc.audit_analysis(
                analysis_id, AuditRequest.model_validate(cfg.get("audit", {})), on_progress=audit_progress
            )
        await self._end_step(
            job_id, steps, WorkflowState.AUDITING,
            detail=f"{summary.verdicts['PASS']} pass, {summary.verdicts['PASS_WITH_WARNING']} warning, {summary.verdicts['FAIL']} fail.",
        )  # fmt: skip

        # 6. reliability report
        await self._begin_step(job_id, steps, WorkflowState.CALCULATING_RELIABILITY)
        report = await self._build_report(job, repro)
        comparison = compare_reports(previous, report) if previous is not None else None
        await self._set(job_id, comparison=comparison, reproducibility=report.reproducibility)
        await self._end_step(
            job_id, steps, WorkflowState.CALCULATING_RELIABILITY,
            detail=f"Reliability {report.headline.reliability_score:.1f} ({report.headline.reliability_level}).",
        )  # fmt: skip
        await self._finish(job_id, WorkflowState.COMPLETED)

    # ------------------------------------------------------------------ helpers
    def _analysis_service(self, session: AsyncSession) -> AnalysisService:
        storage = self.storage
        planner = AnalysisPlanner(self.planner_llm, max_attempts=self.settings.planner_max_attempts)
        return AnalysisService(session, DatasetService(session, storage), planner)

    async def _analysis(self, analysis_id: uuid.UUID) -> Analysis:
        async with self.session_factory() as s:
            analysis = await s.get(Analysis, analysis_id)
            s.expunge(analysis)
            return analysis

    async def _await_multiverse(self, job_id: uuid.UUID, analysis_id: uuid.UUID) -> None:
        cancelled = False
        while True:
            async with self.session_factory() as s:
                status = await s.scalar(select(Analysis.multiverse_status).where(Analysis.id == analysis_id))
                if status != MultiverseStatus.RUNNING:
                    break
                if not cancelled and await self._cancel_requested(job_id):
                    try:
                        await MultiverseService(s, self.multiverse_dispatcher, self.settings).cancel(analysis_id)
                    except AppError:
                        pass  # it finished in the meantime
                    cancelled = True
            await asyncio.sleep(self.poll_interval)
        if cancelled or status == MultiverseStatus.CANCELLED or await self._cancel_requested(job_id):
            raise _Cancelled

    async def _latest_report(self, analysis_id: uuid.UUID) -> FinalReport | None:
        async with self.session_factory() as s:
            rec = await s.scalar(
                select(ReliabilityReportRecord)
                .where(ReliabilityReportRecord.analysis_id == analysis_id)
                .order_by(ReliabilityReportRecord.created_at.desc())
                .limit(1)
            )
            return FinalReport.model_validate(rec.report) if rec else None

    async def _base_reproducibility(self, job: AnalysisJob, analysis_id: uuid.UUID) -> dict[str, Any]:
        async with self.session_factory() as s:
            analysis = await s.get(Analysis, analysis_id)
            dataset = await s.get(Dataset, analysis.dataset_id)
            path = self.storage.path_for(dataset.stored_filename)
        digest = await asyncio.to_thread(sha256_file, path)
        return {
            "environment": environment_info(self.settings),
            "settings": settings_snapshot(self.settings),
            "seed": job.seed,
            "job_config": job.config,
            "dataset": {
                "id": str(dataset.id), "sha256": digest, "size_bytes": dataset.file_size_bytes,
                "original_filename": dataset.original_filename,
            },  # fmt: skip
            "working_dataset": {
                "fingerprint": dataset.working_fingerprint,
                "transformations": [{"kind": t.get("kind"), "column": t.get("column") or t.get("columns")} for t in (dataset.working_specs or [])],
                "specs": list(dataset.working_specs or []),
                "note": "Analyses ran on the original file with these approved transformations replayed (empty = unmodified data).",
            },
            "request_id": job.request_id,
            "note": "The pipeline is deterministic given the same dataset, plan and configuration; "
            "LLM calls (planning, methodological review) are the only non-deterministic parts.",
        }

    async def _build_report(self, job: AnalysisJob, repro: dict[str, Any]) -> FinalReport:
        cfg = job.config
        weights = ReliabilityConfig.model_validate(cfg["reliability"]) if cfg.get("reliability") else config_from_settings(self.settings)
        async with self.session_factory() as s:
            analysis, records, reliability, sensitivity, curve, audits = await ReliabilityService(
                s, self.settings
            ).compute_all(job.analysis_id, weights)
            dataset = await DatasetService(s, self.storage).get_dataset(analysis.dataset_id)
            plan = AnalysisPlan.model_validate(analysis.plan)
            repro = {
                **repro,
                "plan_sha256": sha256_json(analysis.plan),
                "specification_set_sha256": specification_set_hash(
                    r.spec.spec_hash for r in records
                ),
                "reliability_config": reliability.config.model_dump(),
                "multiverse_generation": (analysis.multiverse_config or {}).get("generation"),
            }
            report = build_final_report(
                analysis_id=job.analysis_id,
                job_id=job.id,
                question=analysis.question,
                dataset=DatasetSummary(
                    id=dataset.id, original_filename=dataset.original_filename, file_type=dataset.file_type,
                    row_count=dataset.row_count, column_count=dataset.column_count, quality_score=dataset.quality_score,
                ),  # fmt: skip
                plan=plan,
                primary_result=AnalysisResult.model_validate(analysis.result) if analysis.result else None,
                records=records,
                reliability=reliability,
                sensitivity=sensitivity,
                curve=curve,
                audits=audits,
                reproducibility=repro,
            )
            s.add(
                ReliabilityReportRecord(
                    analysis_id=job.analysis_id, job_id=job.id,
                    reliability_score=report.headline.reliability_score,
                    classification=report.headline.reliability_level,
                    report=report.model_dump(mode="json"),
                )
            )  # fmt: skip
            await s.commit()
        return report


class InProcessWorkflowDispatcher:
    """Runs workflow jobs as asyncio tasks inside the API process."""

    def __init__(self, orchestrator: WorkflowOrchestrator) -> None:
        self.orchestrator = orchestrator
        self._tasks: dict[uuid.UUID, asyncio.Task] = {}

    async def submit(self, job_id: uuid.UUID, *, wait: bool = False) -> None:
        task = asyncio.create_task(self.orchestrator.execute(job_id), name=f"workflow-{job_id}")
        self._tasks[job_id] = task
        task.add_done_callback(lambda t, jid=job_id: self._tasks.pop(jid, None))
        if wait:
            await asyncio.shield(task)

    async def shutdown(self) -> None:
        tasks = [t for t in self._tasks.values() if not t.done()]
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def recover_interrupted(self) -> int:
        """At startup: jobs left active by a previous process cannot continue."""
        from app.schemas.workflow import TERMINAL_STATES

        async with self.orchestrator.session_factory() as s:
            ids = list(
                await s.scalars(
                    select(AnalysisJob.id).where(
                        AnalysisJob.state.notin_(list(TERMINAL_STATES) + [WorkflowState.CREATED])
                    )
                )
            )
        for jid in ids:
            await self.orchestrator._finish(jid, WorkflowState.FAILED, error=("interrupted", "The server restarted before the workflow finished."))
        return len(ids)
