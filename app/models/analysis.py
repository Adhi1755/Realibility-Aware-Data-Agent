from __future__ import annotations

import uuid
from typing import Any

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, Enum, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.dataset_profile import JSONType
from app.schemas.analysis import AnalysisStatus, MultiverseStatus, RunStatus
from app.schemas.audit import AuditVerdict
from app.schemas.workflow import WorkflowState


class Analysis(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "analyses"
    __table_args__ = (Index("ix_analyses_dataset_id", "dataset_id"),)

    dataset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False
    )
    question: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[AnalysisStatus] = mapped_column(
        Enum(
            AnalysisStatus,
            native_enum=False,
            length=20,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=AnalysisStatus.PENDING,
    )
    plan: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    llm_model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    multiverse_status: Mapped[MultiverseStatus] = mapped_column(
        Enum(MultiverseStatus, native_enum=False, length=20, values_callable=lambda e: [m.value for m in e]),
        nullable=False,
        default=MultiverseStatus.NOT_STARTED,
        server_default=MultiverseStatus.NOT_STARTED.value,
    )
    multiverse_config: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    multiverse_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    multiverse_finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AnalysisRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One executed (or queued) analytical specification of an Analysis."""

    __tablename__ = "analysis_runs"
    __table_args__ = (
        UniqueConstraint("analysis_id", "spec_hash", name="uq_analysis_runs_analysis_spec"),
        Index("ix_analysis_runs_analysis_id_status", "analysis_id", "status"),
    )

    analysis_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("analyses.id", ondelete="CASCADE"), nullable=False
    )
    run_index: Mapped[int] = mapped_column(Integer, nullable=False)
    is_baseline: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    spec_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[RunStatus] = mapped_column(
        Enum(RunStatus, native_enum=False, length=20, values_callable=lambda e: [m.value for m in e]),
        nullable=False,
        default=RunStatus.QUEUED,
    )
    specification: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_details: Mapped[dict[str, Any] | list[Any] | None] = mapped_column(JSONType, nullable=True)
    duration_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuditResult(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Independent audit of one AnalysisRun (deterministic checks + reproducibility + LLM review)."""

    __tablename__ = "audit_results"
    __table_args__ = (
        UniqueConstraint("run_id", name="uq_audit_results_run"),
        Index("ix_audit_results_analysis_id", "analysis_id"),
    )

    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False
    )
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("analyses.id", ondelete="CASCADE"), nullable=False
    )
    verdict: Mapped[AuditVerdict] = mapped_column(
        Enum(AuditVerdict, native_enum=False, length=20, values_callable=lambda e: [m.value for m in e]),
        nullable=False,
    )
    deterministic_verdict: Mapped[AuditVerdict] = mapped_column(
        Enum(AuditVerdict, native_enum=False, length=20, values_callable=lambda e: [m.value for m in e]),
        nullable=False,
    )
    checks: Mapped[list[Any]] = mapped_column(JSONType, nullable=False)
    reproducibility: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    llm_status: Mapped[str] = mapped_column(String(20), nullable=False)
    llm_model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    llm_review: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    llm_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    failure_reasons: Mapped[list[Any]] = mapped_column(JSONType, nullable=False)
    warnings: Mapped[list[Any]] = mapped_column(JSONType, nullable=False)


class AnalysisJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One execution of the end-to-end RADA workflow for an analysis (initial run or rerun)."""

    __tablename__ = "analysis_jobs"
    __table_args__ = (Index("ix_analysis_jobs_analysis_id", "analysis_id"),)

    analysis_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("analyses.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(10), nullable=False)  # "run" | "rerun"
    parent_job_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    state: Mapped[WorkflowState] = mapped_column(
        Enum(WorkflowState, native_enum=False, length=32, values_callable=lambda e: [m.value for m in e]),
        nullable=False,
        default=WorkflowState.CREATED,
    )
    steps: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    config: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    seed: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    reproducibility: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    comparison: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ReliabilityReportRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Immutable snapshot of the unified final report produced by a workflow job."""

    __tablename__ = "reliability_reports"
    __table_args__ = (Index("ix_reliability_reports_analysis_id", "analysis_id"),)

    analysis_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("analyses.id", ondelete="CASCADE"), nullable=False
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    reliability_score: Mapped[float] = mapped_column(Float, nullable=False)
    classification: Mapped[str] = mapped_column(String(20), nullable=False)
    report: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
