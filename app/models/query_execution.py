from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import ForeignKey, Index, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.dataset_profile import JSONType


class QueryExecution(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One structured, verified analysis: the full execution record is stored as JSON (the record is the evidence)."""

    __tablename__ = "query_executions"
    __table_args__ = (Index("ix_query_executions_dataset_id", "dataset_id"),)

    dataset_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False)
    dataset_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    engine_version: Mapped[str] = mapped_column(String(20), nullable=False)
    record: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    rerun_of_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("query_executions.id", ondelete="SET NULL"), nullable=True)
    reproduction: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
