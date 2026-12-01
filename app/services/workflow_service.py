"""API-facing workflow operations: start / rerun / cancel / status / report / history.

The heavy lifting is in the orchestrator; this class only creates jobs, reads state and shapes responses.
"""

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import ConflictError, NotFoundError
from app.core.logging import get_logger, request_id_ctx
from app.models import Analysis, AnalysisJob, AuditResult, Dataset, ReliabilityReportRecord
from app.schemas.analysis import AnalysisStatus, MultiverseStatus
from app.schemas.report import FinalReport
from app.schemas.workflow import (
    TERMINAL_STATES,
    AnalysisSummary,
    RerunRequest,
    RunWorkflowRequest,
    StepStatus,
    WorkflowState,
    WorkflowStatusRead,
)
from app.services.multiverse_service import MultiverseService
from app.services.orchestrator import WorkflowDispatcher
from app.services.workflow_progress import audit_counts, build_steps, current_step, new_steps, overall_progress

logger = get_logger(__name__)


class WorkflowService:
    def __init__(
        self, session: AsyncSession, dispatcher: WorkflowDispatcher, multiverse: MultiverseService, settings: Settings
    ) -> None:
        self.session = session
        self.dispatcher = dispatcher
        self.multiverse = multiverse
        self.settings = settings

    # ------------------------------------------------------------------ queries
    async def _analysis(self, analysis_id: uuid.UUID) -> Analysis:
        analysis = await self.session.get(Analysis, analysis_id)
        if analysis is None:
            raise NotFoundError(f"Analysis {analysis_id} not found.")
        return analysis

    async def latest_job(self, analysis_id: uuid.UUID) -> AnalysisJob | None:
        return await self.session.scalar(
            select(AnalysisJob)
            .where(AnalysisJob.analysis_id == analysis_id)
            .order_by(AnalysisJob.created_at.desc(), AnalysisJob.id.desc())
            .limit(1)
        )

    async def _active_job(self, analysis_id: uuid.UUID) -> AnalysisJob | None:
        job = await self.latest_job(analysis_id)
        return job if job is not None and job.state not in TERMINAL_STATES else None

    # ------------------------------------------------------------------ commands
    async def start_run(self, analysis_id: uuid.UUID, req: RunWorkflowRequest) -> WorkflowStatusRead:
        analysis = await self._analysis(analysis_id)
        job = await self.latest_job(analysis_id)
        if job is not None and job.state not in TERMINAL_STATES:
            raise ConflictError("A workflow is already running for this analysis.", details={"job_id": str(job.id)})
        if job is not None and job.state is WorkflowState.COMPLETED:
            raise ConflictError("The workflow already completed; use POST /analyses/{id}/rerun to reproduce it.")
        if analysis.status in (AnalysisStatus.PLANNING, AnalysisStatus.EXECUTING) and job is None:
            raise ConflictError("The analysis is still being created.")
        config: dict[str, Any] = {
            "multiverse": req.multiverse.model_dump(mode="json", exclude={"wait", "replace"}),
            "audit": req.audit.model_dump(mode="json"),
            "reliability": req.reliability.model_dump(mode="json") if req.reliability else None,
            "reuse_plan": True,
        }
        seed = req.seed if req.seed is not None else self.settings.workflow_default_seed
        return await self._submit(analysis_id, "run", config, seed, None, req.wait)

    async def rerun(self, analysis_id: uuid.UUID, req: RerunRequest) -> WorkflowStatusRead:
        await self._analysis(analysis_id)
        job = await self.latest_job(analysis_id)
        if job is not None and job.state not in TERMINAL_STATES:
            raise ConflictError("A workflow is already running for this analysis.", details={"job_id": str(job.id)})
        done = await self.session.scalar(
            select(AnalysisJob)
            .where(AnalysisJob.analysis_id == analysis_id, AnalysisJob.state == WorkflowState.COMPLETED)
            .order_by(AnalysisJob.created_at.desc())
            .limit(1)
        )
        if done is None:
            raise ConflictError("Nothing to rerun: this analysis has no completed workflow.")
        config = {**done.config, "reuse_plan": req.reuse_plan}
        return await self._submit(analysis_id, "rerun", config, done.seed, done.id, req.wait)

    async def _submit(
        self, analysis_id: uuid.UUID, kind: str, config: dict, seed: int | None, parent: uuid.UUID | None, wait: bool
    ) -> WorkflowStatusRead:
        job = AnalysisJob(
            analysis_id=analysis_id, kind=kind, parent_job_id=parent, state=WorkflowState.CREATED,
            steps=new_steps(), config=config, seed=seed, request_id=request_id_ctx.get(),
        )  # fmt: skip
        self.session.add(job)
        await self.session.commit()
        job_id = job.id
        logger.info("workflow_queued", extra={"job_id": str(job_id), "analysis_id": str(analysis_id), "kind": kind})
        await self.dispatcher.submit(job_id, wait=wait)
        self.session.expire_all()
        return await self.status(analysis_id)

    async def cancel(self, analysis_id: uuid.UUID) -> WorkflowStatusRead:
        await self._analysis(analysis_id)
        job = await self._active_job(analysis_id)
        if job is None:
            raise ConflictError("There is no active workflow to cancel.")
        job.cancel_requested = True
        await self.session.commit()
        logger.info("workflow_cancel_requested", extra={"job_id": str(job.id), "analysis_id": str(analysis_id)})
        self.session.expire_all()
        return await self.status(analysis_id)

    # ------------------------------------------------------------------ status
    async def status(self, analysis_id: uuid.UUID) -> WorkflowStatusRead:
        analysis = await self._analysis(analysis_id)
        base = await self.multiverse.status(analysis_id)
        job = await self.latest_job(analysis_id)
        audited = await self.session.scalar(
            select(func.count()).select_from(AuditResult).where(AuditResult.analysis_id == analysis_id)
        ) or 0
        audit_fraction = audited / base.total_runs if base.total_runs else 0.0

        if job is not None:
            state, raw_steps = job.state, job.steps
        else:  # analyses driven through the individual Phase 2-4 endpoints
            state = WorkflowState.FAILED if analysis.status is AnalysisStatus.FAILED else WorkflowState.CREATED
            raw_steps = new_steps()
            done = StepStatus.COMPLETED.value
            if analysis.plan is not None:
                raw_steps["planning"] = {"status": done}
            if analysis.status is AnalysisStatus.COMPLETED:
                raw_steps["primary_analysis"] = {"status": done}
            if base.total_runs:
                raw_steps["generating_specifications"] = {"status": done}
                raw_steps["running_multiverse"] = {
                    "status": StepStatus.RUNNING.value if analysis.multiverse_status is MultiverseStatus.RUNNING else done
                }
            if audited:
                raw_steps["auditing"] = {"status": done}
        done, total = audit_counts(raw_steps)  # live per-specification progress recorded by the orchestrator
        if total:
            audit_fraction = (done or 0) / total
        steps = build_steps(
            raw_steps, run_fraction=base.progress, audit_fraction=audit_fraction,
            run_counts=(base.finished_runs, base.total_runs),
        )  # fmt: skip
        has_report = (
            await self.session.scalar(
                select(func.count()).select_from(ReliabilityReportRecord).where(ReliabilityReportRecord.analysis_id == analysis_id)
            )
            or 0
        ) > 0
        return WorkflowStatusRead(
            **base.model_dump(),
            job_id=job.id if job else None,
            job_kind=job.kind if job else None,
            workflow_state=state,
            current_step=current_step(state),
            overall_progress=overall_progress(state, steps),
            steps=steps,
            cancel_requested=bool(job and job.cancel_requested),
            error_code=job.error_code if job else analysis.error_code,
            error_message=job.error_message if job else analysis.error_message,
            started_at=job.started_at if job else None,
            finished_at=job.finished_at if job else None,
            report_available=has_report,
        )

    # ------------------------------------------------------------------ reports / history
    async def latest_report(self, analysis_id: uuid.UUID) -> FinalReport:
        await self._analysis(analysis_id)
        rec = await self.session.scalar(
            select(ReliabilityReportRecord)
            .where(ReliabilityReportRecord.analysis_id == analysis_id)
            .order_by(ReliabilityReportRecord.created_at.desc(), ReliabilityReportRecord.id.desc())
            .limit(1)
        )
        if rec is None:
            job = await self.latest_job(analysis_id)
            raise ConflictError(
                "The reliability report is not ready; run the workflow with POST /analyses/{id}/run.",
                details={"workflow_state": job.state.value if job else WorkflowState.CREATED.value},
            )
        return FinalReport.model_validate(rec.report)

    async def list_jobs(self, analysis_id: uuid.UUID, limit: int, offset: int) -> tuple[list[AnalysisJob], int]:
        await self._analysis(analysis_id)
        total = await self.session.scalar(
            select(func.count()).select_from(AnalysisJob).where(AnalysisJob.analysis_id == analysis_id)
        ) or 0
        rows = await self.session.scalars(
            select(AnalysisJob)
            .where(AnalysisJob.analysis_id == analysis_id)
            .order_by(AnalysisJob.created_at.desc(), AnalysisJob.id)
            .limit(limit)
            .offset(offset)
        )
        return list(rows), total

    async def list_analyses(
        self, dataset_id: uuid.UUID | None, status: AnalysisStatus | None, limit: int, offset: int,
        owner_id: uuid.UUID | None = None,
    ) -> tuple[list[AnalysisSummary], int]:
        cond = []
        if owner_id is not None:
            cond.append(Analysis.dataset_id.in_(select(Dataset.id).where(Dataset.owner_id == owner_id)))
        if dataset_id is not None:
            cond.append(Analysis.dataset_id == dataset_id)
        if status is not None:
            cond.append(Analysis.status == status)
        total = await self.session.scalar(select(func.count()).select_from(Analysis).where(*cond)) or 0
        analyses = list(
            await self.session.scalars(
                select(Analysis).where(*cond).order_by(Analysis.created_at.desc(), Analysis.id).limit(limit).offset(offset)
            )
        )
        ids = [a.id for a in analyses]
        jobs: dict[uuid.UUID, AnalysisJob] = {}
        reports: dict[uuid.UUID, ReliabilityReportRecord] = {}
        if ids:
            for j in await self.session.scalars(
                select(AnalysisJob).where(AnalysisJob.analysis_id.in_(ids)).order_by(AnalysisJob.created_at)
            ):
                jobs[j.analysis_id] = j  # later rows overwrite -> latest job
            for r in await self.session.scalars(
                select(ReliabilityReportRecord).where(ReliabilityReportRecord.analysis_id.in_(ids)).order_by(ReliabilityReportRecord.created_at)
            ):
                reports[r.analysis_id] = r
        items = [
            AnalysisSummary(
                id=a.id, dataset_id=a.dataset_id, question=a.question, status=a.status.value,
                workflow_state=jobs[a.id].state if a.id in jobs else (WorkflowState.FAILED if a.status is AnalysisStatus.FAILED else WorkflowState.CREATED),
                reliability_score=reports[a.id].reliability_score if a.id in reports else None,
                reliability_level=reports[a.id].classification if a.id in reports else None,
                created_at=a.created_at,
            )  # fmt: skip
            for a in analyses
        ]
        return items, total
