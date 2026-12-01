from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.dataset_profile import JSONType


class DatasetTransformation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One approved step in the working dataset's history. Undone steps stay as an audit trail."""

    __tablename__ = "dataset_transformations"
    __table_args__ = (UniqueConstraint("dataset_id", "sequence", name="uq_transformation_sequence"), Index("ix_transformations_dataset_id", "dataset_id"))

    dataset_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    columns: Mapped[list[str]] = mapped_column(JSONType, nullable=False)
    spec: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    report: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="applied")  # applied | undone
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="manual")  # manual | bulk_safe
    undone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
