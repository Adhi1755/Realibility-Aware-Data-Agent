"""Complete analytical lineage of an analysis, read straight from the stored records."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import NotFoundError
from app.models import Analysis, AnalysisJob, AnalysisRun, AuditResult, ReliabilityReportRecord
from app.schemas.analysis import AnalysisPlan, AnalysisResult
from app.schemas.profile import DatasetProfileRead
from app.schemas.report import (
    Provenance,
    ProvenanceAudit,
    ProvenanceRun,
    ProvenanceSpecification,
)
from app.schemas.workflow import JobRead
from app.services.dataset_service import DatasetService
from app.services.reproducibility import environment_info


class ProvenanceService:
    def __init__(self, session: AsyncSession, datasets: DatasetService, settings: Settings) -> None:
        self.session = session
        self.datasets = datasets
        self.settings = settings

    async def get(self, analysis_id: uuid.UUID) -> Provenance:
        analysis = await self.session.get(Analysis, analysis_id)
        if analysis is None:
            raise NotFoundError(f"Analysis {analysis_id} not found.")
        dataset = await self.datasets.get_dataset(analysis.dataset_id)
        runs = list(
            await self.session.scalars(
                select(AnalysisRun).where(AnalysisRun.analysis_id == analysis_id).order_by(AnalysisRun.run_index)
            )
        )
        audits = {
            a.run_id: a
            for a in await self.session.scalars(select(AuditResult).where(AuditResult.analysis_id == analysis_id))
        }
        jobs = list(
            await self.session.scalars(
                select(AnalysisJob).where(AnalysisJob.analysis_id == analysis_id).order_by(AnalysisJob.created_at)
            )
        )
        record = await self.session.scalar(
            select(ReliabilityReportRecord)
            .where(ReliabilityReportRecord.analysis_id == analysis_id)
            .order_by(ReliabilityReportRecord.created_at.desc())
            .limit(1)
        )
        calculation = None
        if record is not None:
            rel = record.report["reliability"]
            calculation = {
                "report_id": str(record.id),
                "job_id": str(record.job_id) if record.job_id else None,
                "calculated_at": record.created_at.isoformat(),
                "reliability_score": record.reliability_score,
                "classification": record.classification,
                "weights": rel["config"],
                "formula": rel["formula"],
                "components": rel["components"],
                "inputs": {
                    "total_runs": rel["total_runs"], "valid_runs": rel["valid_runs"],
                    "data_quality_score": rel["data_quality_score"],
                },  # fmt: skip
                "disclaimer": rel["disclaimer"],
            }
        base = f"/api/v1/analyses/{analysis_id}"
        return Provenance(
            analysis_id=analysis_id,
            generated_at=datetime.now(timezone.utc),
            dataset={
                "id": str(dataset.id), "original_filename": dataset.original_filename,
                "stored_filename": dataset.stored_filename, "file_type": dataset.file_type,
                "file_size_bytes": dataset.file_size_bytes, "row_count": dataset.row_count,
                "column_count": dataset.column_count, "uploaded_at": dataset.created_at.isoformat(),
                "sha256": next((j.reproducibility["dataset"]["sha256"] for j in reversed(jobs) if j.reproducibility), None),
            },  # fmt: skip
            profile=DatasetProfileRead.model_validate(dataset.profile) if dataset.profile else None,
            question=analysis.question,
            plan=AnalysisPlan.model_validate(analysis.plan) if analysis.plan else None,
            planner={"model": analysis.llm_model},
            primary_analysis={
                "status": analysis.status.value,
                "result": AnalysisResult.model_validate(analysis.result).model_dump(mode="json") if analysis.result else None,
                "error_code": analysis.error_code,
                "error_message": analysis.error_message,
            },
            multiverse={
                "status": analysis.multiverse_status.value,
                "config": analysis.multiverse_config,
                "started_at": analysis.multiverse_started_at.isoformat() if analysis.multiverse_started_at else None,
                "finished_at": analysis.multiverse_finished_at.isoformat() if analysis.multiverse_finished_at else None,
                "total_runs": len(runs),
            },
            specifications=[
                ProvenanceSpecification(
                    run_id=r.id, run_index=r.run_index, spec_hash=r.spec_hash, is_baseline=r.is_baseline,
                    specification=r.specification,
                )
                for r in runs
            ],
            runs=[
                ProvenanceRun(
                    run_id=r.id, run_index=r.run_index, status=r.status.value, started_at=r.started_at,
                    finished_at=r.finished_at, duration_ms=r.duration_ms, error_code=r.error_code,
                    error_message=r.error_message,
                )
                for r in runs
            ],
            audits=[
                ProvenanceAudit(
                    run_id=a.run_id, verdict=a.verdict.value, deterministic_verdict=a.deterministic_verdict.value,
                    llm_status=a.llm_status, llm_model=a.llm_model,
                    reproducibility_status=a.reproducibility.get("status", "unknown"),
                    failure_reasons=a.failure_reasons, warnings=a.warnings,
                )
                for a in (audits[r.id] for r in runs if r.id in audits)
            ],
            reliability_calculation=calculation,
            jobs=[JobRead.model_validate(j) for j in jobs],
            environment=environment_info(self.settings),
            links={
                "status": f"{base}/status", "report": f"{base}/report", "runs": f"{base}/runs",
                "audits": f"{base}/audits", "reliability": f"{base}/reliability",
                "sensitivity": f"{base}/sensitivity", "specification_curve": f"{base}/specification-curve",
                "jobs": f"{base}/jobs",
            },
        )
