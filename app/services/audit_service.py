"""Orchestrates the independent audit of every run of an analysis.

Per run: deterministic checks -> reproducibility re-run -> (only if still passing) LLM review.
Final verdict = the stricter of deterministic and LLM verdicts, so the LLM can never rescue a
deterministic failure. Computation runs concurrently; database writes are serial.
"""

import asyncio
import uuid
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import pandas as pd
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import AppError, ConflictError, NotFoundError
from app.core.logging import get_logger
from app.models import Analysis, AnalysisRun, AuditResult, Dataset, DatasetProfile
from app.schemas.analysis import AnalysisPlan, AnalysisResult, MultiverseStatus, RunStatus
from app.schemas.audit import (
    AuditCheck,
    AuditRequest,
    AuditSummary,
    AuditVerdict,
    CheckStatus,
    LLMAuditReview,
    LLMReviewStatus,
    ReproducibilityCheck,
    ReproducibilityStatus,
    worst_verdict,
)
from app.schemas.profile import ColumnProfile
from app.schemas.specification import AnalysisSpecification
from app.services.analysis_executor import execute_analysis
from app.services.audit_checks import (
    DatasetContext,
    deterministic_verdict,
    reproducibility_as_check,
    run_deterministic_checks,
    skipped_reproducibility,
    verify_reproducibility,
)
from app.services.auditor import MethodologicalAuditor
from app.readiness.working import load_working_dataframe
from app.services.file_storage import FileStorage

logger = get_logger(__name__)


@dataclass
class _Outcome:
    run: AnalysisRun
    checks: list[AuditCheck]
    repro: ReproducibilityCheck
    det_verdict: AuditVerdict
    verdict: AuditVerdict
    llm_status: LLMReviewStatus
    llm_review: LLMAuditReview | None
    llm_error: str | None
    failure_reasons: list[str]
    warnings: list[str]
    has_result: bool


class AuditService:
    def __init__(
        self,
        session: AsyncSession,
        storage: FileStorage,
        auditor: MethodologicalAuditor,
        settings: Settings,
        compute: Callable[..., AnalysisResult] = execute_analysis,
    ) -> None:
        self.session = session
        self.storage = storage
        self.auditor = auditor
        self.settings = settings
        self.compute = compute  # injectable for reproducibility tests

    async def audit_analysis(
        self,
        analysis_id: uuid.UUID,
        request: AuditRequest,
        on_progress: Callable[[int, int], Awaitable[None]] | None = None,
    ) -> AuditSummary:
        """Audit every run. `on_progress(done, total)` is awaited after each run is audited (for live status)."""
        analysis = await self.session.get(Analysis, analysis_id)
        if analysis is None:
            raise NotFoundError(f"Analysis {analysis_id} not found.")
        if analysis.multiverse_status == MultiverseStatus.NOT_STARTED:
            raise ConflictError("Run the multiverse before auditing.")
        if analysis.multiverse_status == MultiverseStatus.RUNNING:
            raise ConflictError("The multiverse is still running; audit after it finishes.")
        runs = list(
            await self.session.scalars(
                select(AnalysisRun).where(AnalysisRun.analysis_id == analysis_id).order_by(AnalysisRun.run_index)
            )
        )
        if not runs:
            raise ConflictError("This analysis has no runs to audit.")

        plan = AnalysisPlan.model_validate(analysis.plan)
        dataset = await self.session.get(Dataset, analysis.dataset_id)
        profile = await self.session.scalar(
            select(DatasetProfile).where(DatasetProfile.dataset_id == analysis.dataset_id)
        )
        columns = [ColumnProfile.model_validate(c) for c in (profile.columns if profile else [])]
        path = self.storage.path_for(dataset.stored_filename) if dataset else None
        file_exists = bool(path and path.exists())
        ctx = DatasetContext(
            dataset_exists=dataset is not None and profile is not None,
            file_exists=file_exists,
            row_count=dataset.row_count if dataset else 0,
            column_types={c.name: c.inferred_type for c in columns},
        )
        df: pd.DataFrame | None = None
        if request.reproducibility and file_exists:
            try:
                df = await asyncio.to_thread(load_working_dataframe, path, dataset.file_type, list(dataset.working_specs or []))
            except Exception:
                logger.exception("audit_dataset_load_failed", extra={"analysis_id": str(analysis_id)})

        log = {"analysis_id": str(analysis_id), "runs": len(runs)}
        logger.info("audit_started", extra={**log, "llm_review": request.llm_review, "reproducibility": request.reproducibility})
        sem = asyncio.Semaphore(max(1, self.settings.audit_llm_concurrency))
        cap = self.settings.audit_llm_max_reviews
        review_ids = {r.id for r in runs[:cap]} if cap is not None else None  # runs are ordered; the baseline is first
        done = 0

        async def tracked(run: AnalysisRun) -> _Outcome:
            nonlocal done
            outcome = await self._audit_run(
                run, analysis.question, plan, ctx, columns, df, request, sem, review_ids is None or run.id in review_ids
            )
            done += 1
            if on_progress is not None:
                try:
                    await on_progress(done, len(runs))
                except Exception:  # progress reporting must never break an audit
                    logger.exception("audit_progress_callback_failed", extra=log)
            return outcome

        if on_progress is not None:
            await on_progress(0, len(runs))
        outcomes = await asyncio.gather(*(tracked(run) for run in runs))
        summary = await self._persist(analysis_id, outcomes)
        logger.info("audit_finished", extra={**log, "verdicts": summary.verdicts})
        return summary

    async def _audit_run(
        self,
        run: AnalysisRun,
        question: str,
        plan: AnalysisPlan,
        ctx: DatasetContext,
        columns: list[ColumnProfile],
        df: pd.DataFrame | None,
        request: AuditRequest,
        sem: asyncio.Semaphore,
        review_allowed: bool = True,
    ) -> _Outcome:
        spec = AnalysisSpecification.model_validate(run.specification)
        result: AnalysisResult | None = None
        result_error: str | None = None
        if run.result is not None:
            try:
                result = AnalysisResult.model_validate(run.result)
            except ValidationError:
                result_error = "The stored result is malformed."

        checks = run_deterministic_checks(
            run_status=run.status, error_code=run.error_code, result=result, result_error=result_error,
            spec=spec, plan=plan, ctx=ctx,
        )  # fmt: skip
        pre_verdict = deterministic_verdict(checks)

        # --- reproducibility: only meaningful for runs that executed and passed the static checks
        if not request.reproducibility:
            repro = skipped_reproducibility("Not requested.")
        elif result is None:
            repro = skipped_reproducibility("No result to reproduce.")
        elif df is None:
            repro = skipped_reproducibility("The dataset could not be loaded for re-execution.")
        elif pre_verdict is AuditVerdict.FAIL:
            repro = skipped_reproducibility("Skipped: the run already failed deterministic checks.")
        else:
            async with sem:
                repro = await asyncio.to_thread(verify_reproducibility, self.compute, df, plan, spec, result)
        checks.append(reproducibility_as_check(repro))
        det_verdict = deterministic_verdict(checks)

        # --- LLM methodological review (never for deterministic failures)
        llm_status, review, llm_error = LLMReviewStatus.SKIPPED, None, None
        if det_verdict is AuditVerdict.FAIL:
            llm_error = "Skipped: the run failed deterministic checks."
        elif not request.llm_review:
            llm_error = "Not requested."
        elif not review_allowed:
            llm_error = "Not reviewed: the AUDIT_LLM_MAX_REVIEWS limit was reached (deterministic checks still ran)."
        else:
            try:
                async with sem:
                    review = await self.auditor.review(question, plan, spec, result, columns, ctx.row_count)
                llm_status = LLMReviewStatus.COMPLETED
            except Exception as exc:
                llm_status = LLMReviewStatus.UNAVAILABLE
                llm_error = exc.message if isinstance(exc, AppError) else f"{type(exc).__name__}: {str(exc)[:200]}"
                logger.warning("audit_llm_unavailable", extra={"run_id": str(run.id), "detail": llm_error})

        verdict = det_verdict if review is None else worst_verdict(det_verdict, review.verdict)
        reasons = [f"{c.name}: {c.message}" for c in checks if c.status is CheckStatus.FAILED]
        warnings = [f"{c.name}: {c.message}" for c in checks if c.status is CheckStatus.WARNING]
        if review is not None:
            warnings += review.warnings
            if review.verdict is AuditVerdict.FAIL:
                reasons.append(f"methodological_review: {review.summary}")
        if llm_status is LLMReviewStatus.UNAVAILABLE:
            warnings.append(f"Methodological LLM review unavailable: {llm_error}")
        return _Outcome(run, checks, repro, det_verdict, verdict, llm_status, review, llm_error, reasons, warnings, result is not None)

    async def _persist(self, analysis_id: uuid.UUID, outcomes: list[_Outcome]) -> AuditSummary:
        existing = {
            a.run_id: a
            for a in await self.session.scalars(select(AuditResult).where(AuditResult.analysis_id == analysis_id))
        }
        for o in outcomes:
            fields = dict(
                verdict=o.verdict,
                deterministic_verdict=o.det_verdict,
                checks=[c.model_dump(mode="json") for c in o.checks],
                reproducibility=o.repro.model_dump(mode="json"),
                llm_status=o.llm_status.value,
                llm_model=self.auditor.model if o.llm_status is not LLMReviewStatus.SKIPPED else None,
                llm_review=o.llm_review.model_dump(mode="json") if o.llm_review else None,
                llm_error=o.llm_error,
                failure_reasons=o.failure_reasons,
                warnings=o.warnings,
            )
            row = existing.get(o.run.id)
            if row is None:
                self.session.add(AuditResult(run_id=o.run.id, analysis_id=analysis_id, **fields))
            else:
                for k, v in fields.items():
                    setattr(row, k, v)
            # Execution failures stay FAILED; executed-but-audit-failed runs are REJECTED.
            if o.verdict is AuditVerdict.FAIL:
                o.run.status = RunStatus.REJECTED if o.has_result else RunStatus.FAILED
            else:
                o.run.status = RunStatus.AUDITED
        await self.session.commit()
        return AuditSummary(
            analysis_id=analysis_id,
            audited_runs=len(outcomes),
            verdicts={v.value: sum(o.verdict is v for o in outcomes) for v in AuditVerdict},
            llm_reviews={s.value: sum(o.llm_status is s for o in outcomes) for s in LLMReviewStatus},
            reproducibility={s.value: sum(o.repro.status is s for o in outcomes) for s in ReproducibilityStatus},
            run_statuses=dict(Counter(o.run.status.value for o in outcomes)),
        )
