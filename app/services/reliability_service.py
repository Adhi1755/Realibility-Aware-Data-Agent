"""Loads runs + audits from the database and delegates every calculation to the pure engines."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import ConflictError, NotFoundError
from app.models import Analysis, AnalysisRun, AuditResult, DatasetProfile
from app.schemas.analysis import AnalysisResult, MultiverseStatus, RunStatus
from app.schemas.audit import AuditVerdict
from app.schemas.reliability import ReliabilityConfig, ReliabilityReport, SensitivityReport, SpecificationCurve
from app.schemas.specification import AnalysisSpecification
from app.services.reliability import compute_reliability
from app.services.run_records import RunRecord
from app.services.sensitivity import compute_sensitivity
from app.services.specification_curve import build_specification_curve


def config_from_settings(settings: Settings) -> ReliabilityConfig:
    return ReliabilityConfig(
        conclusion_agreement=settings.reliability_weight_conclusion,
        significance_stability=settings.reliability_weight_significance,
        effect_stability=settings.reliability_weight_effect,
        audit_pass_rate=settings.reliability_weight_audit,
        data_quality=settings.reliability_weight_quality,
        effect_dispersion_cap=settings.reliability_effect_dispersion_cap,
    )


class ReliabilityService:
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self.session = session
        self.settings = settings

    async def _load(self, analysis_id: uuid.UUID) -> tuple[Analysis, list[RunRecord], list[AuditResult]]:
        analysis = await self.session.get(Analysis, analysis_id)
        if analysis is None:
            raise NotFoundError(f"Analysis {analysis_id} not found.")
        if analysis.multiverse_status == MultiverseStatus.NOT_STARTED:
            raise ConflictError("No multiverse has been run for this analysis.")
        runs = list(
            await self.session.scalars(
                select(AnalysisRun).where(AnalysisRun.analysis_id == analysis_id).order_by(AnalysisRun.run_index)
            )
        )
        if not runs:
            raise ConflictError("This analysis has no runs.")
        busy = [r for r in runs if r.status in (RunStatus.QUEUED, RunStatus.RUNNING)]
        if busy:
            raise ConflictError(f"{len(busy)} run(s) are still queued or running.")
        audits = {
            a.run_id: a
            for a in await self.session.scalars(select(AuditResult).where(AuditResult.analysis_id == analysis_id))
        }
        if not audits:
            raise ConflictError("The runs have not been audited yet; call POST /analyses/{id}/audit first.")
        unaudited = [r for r in runs if r.id not in audits]
        if unaudited:
            raise ConflictError(f"{len(unaudited)} run(s) have not been audited; re-run the audit.")

        records = []
        for run in runs:
            audit = audits[run.id]
            result = AnalysisResult.model_validate(run.result) if run.result is not None else None
            reasons = list(audit.failure_reasons)
            if not reasons and run.error_message:
                reasons = [f"{run.error_code}: {run.error_message}"]
            records.append(
                RunRecord(
                    run_id=run.id,
                    run_index=run.run_index,
                    is_baseline=run.is_baseline,
                    run_status=run.status,
                    spec=AnalysisSpecification.model_validate(run.specification),
                    result=result,
                    verdict=AuditVerdict(audit.verdict) if not isinstance(audit.verdict, AuditVerdict) else audit.verdict,
                    reasons=reasons,
                )
            )
        return analysis, records, list(audits.values())

    async def _records(self, analysis_id: uuid.UUID) -> tuple[Analysis, list[RunRecord]]:
        analysis, records, _ = await self._load(analysis_id)
        return analysis, records

    async def compute_all(self, analysis_id: uuid.UUID, config: ReliabilityConfig | None = None):
        """One consistent snapshot: (analysis, records, reliability, sensitivity, curve, audit rows)."""
        analysis, records, audits = await self._load(analysis_id)
        quality = await self.session.scalar(
            select(DatasetProfile.quality_score).where(DatasetProfile.dataset_id == analysis.dataset_id)
        )
        sensitivity = compute_sensitivity(analysis_id, records)
        reliability = compute_reliability(
            analysis_id, records, quality or 0.0, config or config_from_settings(self.settings), sensitivity
        )
        return analysis, records, reliability, sensitivity, build_specification_curve(analysis_id, records), audits

    async def reliability(self, analysis_id: uuid.UUID, config: ReliabilityConfig | None = None) -> ReliabilityReport:
        analysis, records = await self._records(analysis_id)
        quality = await self.session.scalar(
            select(DatasetProfile.quality_score).where(DatasetProfile.dataset_id == analysis.dataset_id)
        )
        sensitivity = compute_sensitivity(analysis_id, records)
        return compute_reliability(
            analysis_id, records, quality or 0.0, config or config_from_settings(self.settings), sensitivity
        )

    async def sensitivity(self, analysis_id: uuid.UUID) -> SensitivityReport:
        _, records = await self._records(analysis_id)
        return compute_sensitivity(analysis_id, records)

    async def specification_curve(self, analysis_id: uuid.UUID) -> SpecificationCurve:
        _, records = await self._records(analysis_id)
        return build_specification_curve(analysis_id, records)

    async def list_audits(
        self, analysis_id: uuid.UUID, verdict: AuditVerdict | None, limit: int, offset: int
    ) -> tuple[list[AuditResult], int]:
        if await self.session.get(Analysis, analysis_id) is None:
            raise NotFoundError(f"Analysis {analysis_id} not found.")
        cond = [AuditResult.analysis_id == analysis_id]
        if verdict is not None:
            cond.append(AuditResult.verdict == verdict)
        total = await self.session.scalar(select(func.count()).select_from(AuditResult).where(*cond)) or 0
        rows = await self.session.scalars(
            select(AuditResult)
            .join(AnalysisRun, AnalysisRun.id == AuditResult.run_id)
            .where(*cond)
            .order_by(AnalysisRun.run_index)
            .limit(limit)
            .offset(offset)
        )
        return list(rows), total

    async def get_run_audit(self, run_id: uuid.UUID) -> AuditResult:
        if await self.session.get(AnalysisRun, run_id) is None:
            raise NotFoundError(f"Run {run_id} not found.")
        audit = await self.session.scalar(select(AuditResult).where(AuditResult.run_id == run_id))
        if audit is None:
            raise NotFoundError(f"Run {run_id} has not been audited.")
        return audit
