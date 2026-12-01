import uuid
from datetime import datetime, timezone

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import ConflictError, NotFoundError
from app.core.logging import get_logger
from app.models import Analysis, AnalysisRun, DatasetProfile
from app.schemas.analysis import AnalysisPlan, AnalysisStatus
from app.schemas.multiverse import (
    AnalysisStatusRead,
    MultiverseConfig,
    MultiverseStarted,
    MultiverseStatus,
    RunStatus,
)
from app.schemas.profile import ColumnProfile
from app.services.dispatcher import RunDispatcher
from app.services.specification_generator import baseline_hash, generate_specifications, resolve_run_limits

logger = get_logger(__name__)

_FINISHED = {RunStatus.COMPLETED, RunStatus.FAILED, RunStatus.AUDITED, RunStatus.REJECTED}


def _now() -> datetime:
    return datetime.now(timezone.utc)


class MultiverseService:
    def __init__(self, session: AsyncSession, dispatcher: RunDispatcher, settings: Settings) -> None:
        self.session = session
        self.dispatcher = dispatcher
        self.settings = settings

    async def _get_analysis(self, analysis_id: uuid.UUID) -> Analysis:
        analysis = await self.session.get(Analysis, analysis_id)
        if analysis is None:
            raise NotFoundError(f"Analysis {analysis_id} not found.")
        return analysis

    async def _counts(self, analysis_id: uuid.UUID) -> dict[str, int]:
        rows = await self.session.execute(
            select(AnalysisRun.status, func.count())
            .where(AnalysisRun.analysis_id == analysis_id)
            .group_by(AnalysisRun.status)
        )
        counts = {s.value: 0 for s in RunStatus}
        for status, n in rows:
            counts[status.value] = n
        return counts

    async def start(self, analysis_id: uuid.UUID, config: MultiverseConfig) -> MultiverseStarted:
        analysis = await self._get_analysis(analysis_id)
        if analysis.status != AnalysisStatus.COMPLETED or analysis.plan is None:
            raise ConflictError("The primary analysis must be completed before running a multiverse.")
        if analysis.multiverse_status == MultiverseStatus.RUNNING:
            raise ConflictError("A multiverse is already running for this analysis.")
        existing = await self.session.scalar(
            select(func.count()).select_from(AnalysisRun).where(AnalysisRun.analysis_id == analysis_id)
        )
        if existing and not config.replace:
            raise ConflictError("This analysis already has runs; pass replace=true to regenerate them.")

        plan = AnalysisPlan.model_validate(analysis.plan)
        profile = await self.session.scalar(
            select(DatasetProfile).where(DatasetProfile.dataset_id == analysis.dataset_id)
        )
        if profile is None:
            raise NotFoundError("Dataset profile not found.")
        types = {c["name"]: ColumnProfile.model_validate(c).inferred_type for c in profile.columns}

        s = self.settings
        max_runs, min_runs = resolve_run_limits(
            config, s.multiverse_max_runs, s.multiverse_min_runs, s.multiverse_hard_max_runs
        )
        generated = generate_specifications(plan, types, config, max_runs=max_runs, min_runs=min_runs)

        # Claim the analysis atomically so two concurrent requests cannot both start.
        claimed = await self.session.execute(
            update(Analysis)
            .where(Analysis.id == analysis_id, Analysis.multiverse_status != MultiverseStatus.RUNNING)
            .values(
                multiverse_status=MultiverseStatus.RUNNING,
                multiverse_started_at=_now(),
                multiverse_finished_at=None,
                multiverse_config={
                    "request": config.model_dump(mode="json", exclude={"wait", "replace"}),
                    "generation": generated.report.model_dump(mode="json"),
                },
            )
        )
        if claimed.rowcount == 0:
            await self.session.rollback()
            raise ConflictError("A multiverse is already running for this analysis.")
        if existing:
            await self.session.execute(delete(AnalysisRun).where(AnalysisRun.analysis_id == analysis_id))
        base = baseline_hash(plan)
        now = _now()
        await self.session.execute(
            insert(AnalysisRun),
            [
                {
                    "id": uuid.uuid4(),
                    "analysis_id": analysis_id,
                    "run_index": i,
                    "is_baseline": spec.spec_hash == base,
                    "spec_hash": spec.spec_hash,
                    "status": RunStatus.QUEUED,
                    "specification": spec.model_dump(mode="json"),
                    "created_at": now,
                    "updated_at": now,
                }
                for i, spec in enumerate(generated.specifications)
            ],
        )
        await self.session.commit()
        logger.info(
            "multiverse_queued",
            extra={"analysis_id": str(analysis_id), "runs": len(generated.specifications), "truncated": generated.report.truncated},
        )

        await self.dispatcher.submit(analysis_id, wait=config.wait)
        self.session.expire_all()  # the job updated rows through other sessions
        counts = await self._counts(analysis_id)
        refreshed = await self._get_analysis(analysis_id)
        return MultiverseStarted(
            analysis_id=analysis_id,
            multiverse_status=refreshed.multiverse_status,
            total_runs=sum(counts.values()),
            counts=counts,
            generation=generated.report,
        )

    async def cancel(self, analysis_id: uuid.UUID) -> AnalysisStatusRead:
        analysis = await self._get_analysis(analysis_id)
        if analysis.multiverse_status != MultiverseStatus.RUNNING:
            raise ConflictError("No multiverse is running for this analysis.")
        now = _now()
        await self.session.execute(
            update(AnalysisRun)
            .where(AnalysisRun.analysis_id == analysis_id, AnalysisRun.status == RunStatus.QUEUED)
            .values(status=RunStatus.FAILED, error_code="cancelled", error_message="Cancelled before it started.", finished_at=now)
        )
        await self.session.execute(
            update(Analysis)
            .where(Analysis.id == analysis_id, Analysis.multiverse_status == MultiverseStatus.RUNNING)
            .values(multiverse_status=MultiverseStatus.CANCELLED, multiverse_finished_at=now)
        )
        await self.session.commit()
        logger.info("multiverse_cancelled", extra={"analysis_id": str(analysis_id)})
        self.session.expire_all()
        return await self.status(analysis_id)

    async def status(self, analysis_id: uuid.UUID) -> AnalysisStatusRead:
        analysis = await self._get_analysis(analysis_id)
        counts = await self._counts(analysis_id)
        total = sum(counts.values())
        finished = sum(counts[s.value] for s in _FINISHED)
        return AnalysisStatusRead(
            analysis_id=analysis_id,
            analysis_status=analysis.status,
            multiverse_status=analysis.multiverse_status,
            total_runs=total,
            counts=counts,
            finished_runs=finished,
            progress=round(finished / total, 4) if total else 0.0,
            multiverse_started_at=analysis.multiverse_started_at,
            multiverse_finished_at=analysis.multiverse_finished_at,
        )

    async def list_runs(
        self, analysis_id: uuid.UUID, status: RunStatus | None, limit: int, offset: int
    ) -> tuple[list[AnalysisRun], int]:
        await self._get_analysis(analysis_id)
        cond = [AnalysisRun.analysis_id == analysis_id]
        if status is not None:
            cond.append(AnalysisRun.status == status)
        total = await self.session.scalar(select(func.count()).select_from(AnalysisRun).where(*cond)) or 0
        rows = await self.session.scalars(
            select(AnalysisRun).where(*cond).order_by(AnalysisRun.run_index).limit(limit).offset(offset)
        )
        return list(rows), total

    async def get_run(self, run_id: uuid.UUID) -> AnalysisRun:
        run = await self.session.get(AnalysisRun, run_id)
        if run is None:
            raise NotFoundError(f"Run {run_id} not found.")
        return run
