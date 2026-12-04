from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.analysis import AnalysisPlan, AnalysisResult
from app.schemas.profile import DatasetProfileRead
from app.schemas.reliability import (
    Conclusion,
    ReliabilityReport,
    SensitivityReport,
    SpecificationCurve,
)
from app.schemas.workflow import JobRead


class DatasetSummary(BaseModel):
    id: UUID
    original_filename: str
    file_type: str
    row_count: int
    column_count: int
    quality_score: float | None


class Headline(BaseModel):
    """Everything a dashboard header needs; all numbers are computed by the backend."""

    reliability_score: float
    reliability_level: str
    dominant_conclusion: Conclusion | None
    conclusion_stability: float | None
    significance_stability: float | None
    total_runs: int
    valid_runs: int
    supporting_runs: int
    effect_measure: str | None
    effect_min: float | None
    effect_max: float | None
    effect_median: float | None
    main_sensitivity_factor: str | None
    summary: str = Field(description="Plain-language, deterministic summary sentence(s).")
    plain_answer: list[str] = Field(
        default_factory=list,
        description="The answer to the user's question in everyday language, as short paragraphs (answer, size, other factors, confidence, caveat).",
    )


class SupportingRuns(BaseModel):
    conclusion: Conclusion | None
    count: int
    share: float | None  # of valid runs, 0-100
    run_ids: list[UUID]


class CountedText(BaseModel):
    text: str
    count: int


class AuditOverview(BaseModel):
    audited_runs: int
    verdicts: dict[str, int]
    pass_rate: float
    llm_reviews: dict[str, int]
    reproducibility: dict[str, int]
    top_failure_reasons: list[CountedText]
    top_warnings: list[CountedText]


class FinalReport(BaseModel):
    report_version: str = "1"
    analysis_id: UUID
    job_id: UUID | None
    generated_at: datetime
    question: str
    dataset: DatasetSummary
    plan: AnalysisPlan
    primary_result: AnalysisResult | None
    headline: Headline
    reliability: ReliabilityReport
    supporting_runs: SupportingRuns
    audit: AuditOverview
    sensitivity: SensitivityReport
    specification_curve: SpecificationCurve
    reproducibility: dict[str, Any]
    disclaimer: str


# ---- provenance
class ProvenanceSpecification(BaseModel):
    run_id: UUID
    run_index: int
    spec_hash: str
    is_baseline: bool
    specification: dict[str, Any]


class ProvenanceRun(BaseModel):
    run_id: UUID
    run_index: int
    status: str
    started_at: datetime | None
    finished_at: datetime | None
    duration_ms: float | None
    error_code: str | None
    error_message: str | None


class ProvenanceAudit(BaseModel):
    run_id: UUID
    verdict: str
    deterministic_verdict: str
    llm_status: str
    llm_model: str | None
    reproducibility_status: str
    failure_reasons: list[str]
    warnings: list[str]


class Provenance(BaseModel):
    analysis_id: UUID
    generated_at: datetime
    dataset: dict[str, Any]
    profile: DatasetProfileRead | None
    question: str
    plan: AnalysisPlan | None
    planner: dict[str, Any]
    primary_analysis: dict[str, Any]
    multiverse: dict[str, Any]
    specifications: list[ProvenanceSpecification]
    runs: list[ProvenanceRun]
    audits: list[ProvenanceAudit]
    reliability_calculation: dict[str, Any] | None
    jobs: list[JobRead]
    environment: dict[str, Any]
    links: dict[str, str]
