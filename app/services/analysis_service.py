import asyncio
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError, ConflictError, DatasetFileMissingError, NotFoundError
from app.core.logging import get_logger
from app.models import Analysis
from app.schemas.analysis import AnalysisPlan, AnalysisResult, AnalysisStatus
from app.schemas.profile import ColumnProfile
from app.services.analysis_executor import execute_analysis
from app.services.analysis_planner import AnalysisPlanner
from app.core.exceptions import DataNotReadyError
from app.readiness.gate import evaluate_plan_readiness
from app.readiness.working import load_working_dataframe
from app.schemas.readiness import ReadinessState
from app.services.dataset_service import DatasetService

logger = get_logger(__name__)


class AnalysisService:
    """Phase 2: question -> validated plan -> deterministic primary analysis.

    `create_analysis` does everything synchronously (original behaviour). The workflow orchestrator uses the
    finer-grained `plan` / `execute_primary` steps on an analysis created with `execute=False`.
    """

    def __init__(self, session: AsyncSession, datasets: DatasetService, planner: AnalysisPlanner) -> None:
        self.session = session
        self.datasets = datasets
        self.planner = planner

    async def create_analysis(self, dataset_id: uuid.UUID, question: str, *, execute: bool = True) -> Analysis:
        await self.datasets.get_dataset(dataset_id)  # 404 if missing
        analysis = Analysis(
            dataset_id=dataset_id,
            question=question.strip(),
            status=AnalysisStatus.PLANNING if execute else AnalysisStatus.PENDING,
            llm_model=self.planner.llm.model,
        )
        self.session.add(analysis)
        await self.session.commit()
        analysis_id = analysis.id
        logger.info("analysis_created", extra={"analysis_id": str(analysis_id), "dataset_id": str(dataset_id), "execute": execute})
        if not execute:
            return analysis

        await self._guarded(analysis_id, self._plan_and_primary)
        return await self.get_analysis(analysis_id)

    async def _plan_and_primary(self, analysis_id: uuid.UUID) -> None:
        plan = await self._plan(analysis_id)
        await self._primary(analysis_id, plan)

    # ---- steps used by the orchestrator (each marks the analysis failed on error)
    async def plan(self, analysis_id: uuid.UUID) -> AnalysisPlan:
        return await self._guarded(analysis_id, self._plan)

    async def execute_primary(self, analysis_id: uuid.UUID) -> AnalysisResult:
        async def step(aid: uuid.UUID) -> AnalysisResult:
            analysis = await self.get_analysis(aid)
            if analysis.plan is None:
                raise ConflictError("The analysis has no plan yet.")
            return await self._primary(aid, AnalysisPlan.model_validate(analysis.plan))

        return await self._guarded(analysis_id, step)

    async def _plan(self, analysis_id: uuid.UUID) -> AnalysisPlan:
        analysis = await self.get_analysis(analysis_id)
        dataset = await self.datasets.get_dataset(analysis.dataset_id)
        columns = [ColumnProfile.model_validate(c) for c in dataset.profile.columns]
        analysis.status = AnalysisStatus.PLANNING
        analysis.error_code = analysis.error_message = None
        analysis.llm_model = self.planner.llm.model
        await self.session.commit()
        plan = await self.planner.create_plan(analysis.question, columns, dataset.row_count)
        analysis.plan = plan.model_dump(mode="json")
        analysis.status = AnalysisStatus.EXECUTING
        await self.session.commit()
        return plan

    async def _primary(self, analysis_id: uuid.UUID, plan: AnalysisPlan) -> AnalysisResult:
        analysis = await self.get_analysis(analysis_id)
        dataset = await self.datasets.get_dataset(analysis.dataset_id)
        analysis.status = AnalysisStatus.EXECUTING
        await self.session.commit()
        result = await self._execute(self.datasets.storage.path_for(dataset.stored_filename), dataset.file_type, plan, list(dataset.working_specs or []))
        analysis.result = result.model_dump(mode="json")
        analysis.status = AnalysisStatus.COMPLETED
        await self.session.commit()
        logger.info(
            "analysis_completed",
            extra={"analysis_id": str(analysis_id), "method": plan.method.value, "p_value": result.p_value, "n": result.sample_size},
        )
        return result

    async def _guarded(self, analysis_id: uuid.UUID, step):
        log = {"analysis_id": str(analysis_id)}
        try:
            return await step(analysis_id)
        except AppError as exc:
            await self._mark_failed(analysis_id, exc.code, exc.message, log)
            exc.context = {"analysis_id": str(analysis_id)}
            raise
        except Exception:
            await self._mark_failed(analysis_id, "internal_error", "An unexpected error occurred.", log)
            logger.exception("analysis_crashed", extra=log)
            raise

    async def _execute(self, path, file_type: str, plan: AnalysisPlan, specs: list | None = None) -> AnalysisResult:
        if not path.exists():
            raise DatasetFileMissingError("The stored dataset file is missing.")
        # Readiness gate: the plan must be runnable on the working (validated) dataset. Missing values / outliers alone never block.
        verdict = await asyncio.to_thread(evaluate_plan_readiness, path, file_type, specs, plan)
        if verdict.status is ReadinessState.BLOCKED:
            blocking = [c for c in verdict.checks if c.level == "blocking"]
            raise DataNotReadyError(
                "The data is not ready for this analysis: " + " ".join(c.message for c in blocking),
                details=[c.model_dump() for c in blocking],
            )
        for c in verdict.checks:
            if c.level == "review":
                logger.info("readiness_warning", extra={"code": c.code, "column": c.column})
        # CPU-bound: keep pandas/statsmodels work off the event loop.
        df = await asyncio.to_thread(load_working_dataframe, path, file_type, specs)
        return await asyncio.to_thread(execute_analysis, df, plan)

    async def _mark_failed(self, analysis_id: uuid.UUID, code: str, message: str, log: dict) -> None:
        logger.warning("analysis_failed", extra={**log, "code": code, "detail": message})
        try:
            await self.session.rollback()
            analysis = await self.session.get(Analysis, analysis_id)
            if analysis is not None:
                analysis.status = AnalysisStatus.FAILED
                analysis.error_code = code
                analysis.error_message = message[:2000]
                await self.session.commit()
        except Exception:
            logger.exception("analysis_mark_failed_error", extra=log)

    async def get_analysis(self, analysis_id: uuid.UUID) -> Analysis:
        analysis = await self.session.get(Analysis, analysis_id)
        if analysis is None:
            raise NotFoundError(f"Analysis {analysis_id} not found.")
        return analysis

    async def list_for_dataset(self, dataset_id: uuid.UUID, limit: int, offset: int) -> tuple[list[Analysis], int]:
        await self.datasets.get_dataset(dataset_id)  # 404 if missing
        total = (
            await self.session.scalar(
                select(func.count()).select_from(Analysis).where(Analysis.dataset_id == dataset_id)
            )
            or 0
        )
        rows = await self.session.scalars(
            select(Analysis)
            .where(Analysis.dataset_id == dataset_id)
            .order_by(Analysis.created_at.desc(), Analysis.id)
            .limit(limit)
            .offset(offset)
        )
        return list(rows), total
