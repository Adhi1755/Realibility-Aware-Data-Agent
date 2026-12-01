"""Background job: executes all queued runs of one analysis with bounded concurrency.

All coordination goes through the database (QUEUED -> RUNNING is a conditional UPDATE), so
cancellation works the same whether the job runs in-process or on a future task queue.
"""

import asyncio
import uuid
from datetime import datetime, timezone

import pandas as pd
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.logging import get_logger
from app.models import Analysis, AnalysisRun, Dataset
from app.schemas.analysis import AnalysisPlan
from app.schemas.multiverse import MultiverseStatus, RunStatus
from app.schemas.specification import AnalysisSpecification
from app.readiness.working import load_working_dataframe
from app.services.file_storage import FileStorage
from app.services.run_execution import RunOutcome, SpecificationRunner

logger = get_logger(__name__)


def _now() -> datetime:
    return datetime.now(timezone.utc)


class MultiverseRunner:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        storage: FileStorage,
        spec_runner: SpecificationRunner,
        max_concurrency: int = 4,
    ) -> None:
        self.session_factory = session_factory
        self.storage = storage
        self.spec_runner = spec_runner
        self.max_concurrency = max(1, max_concurrency)

    async def run(self, analysis_id: uuid.UUID) -> None:
        log = {"analysis_id": str(analysis_id)}
        try:
            await self._run(analysis_id, log)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("multiverse_crashed", extra=log)
            await self.fail_remaining(analysis_id, "multiverse_crashed", "The multiverse job crashed.")

    async def _run(self, analysis_id: uuid.UUID, log: dict) -> None:
        async with self.session_factory() as session:
            analysis = await session.get(Analysis, analysis_id)
            dataset = await session.get(Dataset, analysis.dataset_id) if analysis else None
            if analysis is None or dataset is None or analysis.plan is None:
                logger.error("multiverse_missing_inputs", extra=log)
                return
            plan = AnalysisPlan.model_validate(analysis.plan)
            rows = (
                await session.execute(
                    select(AnalysisRun.id, AnalysisRun.specification)
                    .where(AnalysisRun.analysis_id == analysis_id, AnalysisRun.status == RunStatus.QUEUED)
                    .order_by(AnalysisRun.run_index)
                )
            ).all()
            path, file_type = self.storage.path_for(dataset.stored_filename), dataset.file_type
            working_specs = list(dataset.working_specs or [])

        logger.info("multiverse_started", extra={**log, "runs": len(rows), "concurrency": self.max_concurrency})
        try:
            if not path.exists():
                raise FileNotFoundError("dataset file missing")
            df = await asyncio.to_thread(load_working_dataframe, path, file_type, working_specs)
        except Exception as exc:
            logger.error("multiverse_dataset_unavailable", extra={**log, "detail": str(exc)})
            await self.fail_remaining(analysis_id, "dataset_unavailable", "The dataset could not be loaded.")
            return

        sem = asyncio.Semaphore(self.max_concurrency)
        lock = asyncio.Lock()  # one DB session, used by one coroutine at a time
        async with self.session_factory() as session:
            await asyncio.gather(
                *(
                    self._worker(session, lock, sem, df, plan, run_id, AnalysisSpecification.model_validate(spec))
                    for run_id, spec in rows
                )
            )
            await self._finalize(session, analysis_id, log)

    async def _worker(
        self,
        session: AsyncSession,
        lock: asyncio.Lock,
        sem: asyncio.Semaphore,
        df: pd.DataFrame,
        plan: AnalysisPlan,
        run_id: uuid.UUID,
        spec: AnalysisSpecification,
    ) -> None:
        log = {"run_id": str(run_id), "spec_hash": spec.spec_hash}
        try:
            async with sem:
                async with lock:
                    claimed = await session.execute(
                        update(AnalysisRun)
                        .where(AnalysisRun.id == run_id, AnalysisRun.status == RunStatus.QUEUED)
                        .values(status=RunStatus.RUNNING, started_at=_now())
                    )
                    await session.commit()
                if claimed.rowcount == 0:  # cancelled while queued
                    return
                outcome = await self.spec_runner.run(df, plan, spec)
                await self._save(session, lock, run_id, outcome)
            logger.info(
                "run_finished",
                extra={**log, "status": outcome.status.value, "duration_ms": outcome.duration_ms, "error_code": outcome.error_code},
            )
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("run_persist_failed", extra=log)
            outcome = RunOutcome(RunStatus.FAILED, 0.0, error_code="persist_failed", error_message="The run result could not be saved.")
            try:
                await session.rollback()
                await self._save(session, lock, run_id, outcome)
            except Exception:
                logger.exception("run_fallback_persist_failed", extra=log)

    @staticmethod
    async def _save(session: AsyncSession, lock: asyncio.Lock, run_id: uuid.UUID, o: RunOutcome) -> None:
        async with lock:
            await session.execute(
                update(AnalysisRun)
                .where(AnalysisRun.id == run_id)
                .values(
                    status=o.status,
                    result=o.result.model_dump(mode="json") if o.result else None,
                    error_code=o.error_code,
                    error_message=o.error_message,
                    error_details=o.error_details,
                    duration_ms=o.duration_ms,
                    finished_at=_now(),
                )
            )
            await session.commit()

    async def _finalize(self, session: AsyncSession, analysis_id: uuid.UUID, log: dict) -> None:
        completed = await session.scalar(
            select(func.count()).select_from(AnalysisRun).where(
                AnalysisRun.analysis_id == analysis_id, AnalysisRun.status == RunStatus.COMPLETED
            )
        )
        final = MultiverseStatus.COMPLETED if completed else MultiverseStatus.FAILED
        # Only a still-RUNNING multiverse is finalised; CANCELLED stays CANCELLED.
        res = await session.execute(
            update(Analysis)
            .where(Analysis.id == analysis_id, Analysis.multiverse_status == MultiverseStatus.RUNNING)
            .values(multiverse_status=final, multiverse_finished_at=_now())
        )
        await session.commit()
        logger.info(
            "multiverse_finished",
            extra={**log, "status": final.value if res.rowcount else "cancelled", "completed_runs": completed},
        )

    async def recover_interrupted(self) -> int:
        """At startup: multiverses left RUNNING by a previous process can never finish; fail them."""
        async with self.session_factory() as session:
            ids = list(
                await session.scalars(
                    select(Analysis.id).where(Analysis.multiverse_status == MultiverseStatus.RUNNING)
                )
            )
        for analysis_id in ids:
            await self.fail_remaining(analysis_id, "interrupted", "The server restarted before this run finished.")
        return len(ids)

    async def fail_remaining(self, analysis_id: uuid.UUID, code: str, message: str) -> None:
        try:
            async with self.session_factory() as session:
                await session.execute(
                    update(AnalysisRun)
                    .where(
                        AnalysisRun.analysis_id == analysis_id,
                        AnalysisRun.status.in_([RunStatus.QUEUED, RunStatus.RUNNING]),
                    )
                    .values(status=RunStatus.FAILED, error_code=code, error_message=message, finished_at=_now())
                )
                await session.execute(
                    update(Analysis)
                    .where(Analysis.id == analysis_id, Analysis.multiverse_status == MultiverseStatus.RUNNING)
                    .values(multiverse_status=MultiverseStatus.FAILED, multiverse_finished_at=_now())
                )
                await session.commit()
        except Exception:
            logger.exception("multiversefail_remaining_error", extra={"analysis_id": str(analysis_id)})
