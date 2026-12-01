from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import JSON, Float, ForeignKey, Integer, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

JSONType = JSON().with_variant(JSONB(), "postgresql")


class DatasetProfile(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "dataset_profiles"

    dataset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    row_count: Mapped[int] = mapped_column(Integer, nullable=False)
    column_count: Mapped[int] = mapped_column(Integer, nullable=False)
    duplicate_row_count: Mapped[int] = mapped_column(Integer, nullable=False)
    duplicate_row_pct: Mapped[float] = mapped_column(Float, nullable=False)
    missing_cell_count: Mapped[int] = mapped_column(Integer, nullable=False)
    missing_cell_pct: Mapped[float] = mapped_column(Float, nullable=False)
    quality_score: Mapped[float] = mapped_column(Float, nullable=False)
    quality_breakdown: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    columns: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, nullable=False)

    dataset: Mapped["Dataset"] = relationship(back_populates="profile", lazy="raise")


from app.models.dataset import Dataset  # noqa: E402
