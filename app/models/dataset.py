from __future__ import annotations

import uuid

from typing import Any

from sqlalchemy import JSON, BigInteger, ForeignKey, Index, Integer, String, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

_JSON = JSON().with_variant(JSONB(), "postgresql")


class Dataset(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "datasets"
    __table_args__ = (Index("ix_datasets_owner_id", "owner_id"),)

    # The account that uploaded the file. NULL only for datasets created before accounts existed.
    owner_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    file_type: Mapped[str] = mapped_column(String(10), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    content_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)  # fingerprint of the stored file
    # Data readiness: the ordered, approved transformation specs that define the working dataset (replayed on the untouched original file).
    working_specs: Mapped[list[dict[str, Any]]] = mapped_column(_JSON, nullable=False, default=list)
    working_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    readiness_decisions: Mapped[dict[str, str]] = mapped_column(_JSON, nullable=False, default=dict)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False)
    column_count: Mapped[int] = mapped_column(Integer, nullable=False)

    profile: Mapped["DatasetProfile | None"] = relationship(
        back_populates="dataset", cascade="all, delete-orphan", uselist=False, lazy="raise"
    )

    @property
    def quality_score(self) -> float | None:
        return self.profile.quality_score if self.profile else None


from app.models.dataset_profile import DatasetProfile  # noqa: E402
