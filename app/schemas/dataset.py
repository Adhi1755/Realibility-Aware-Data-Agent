from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class DatasetRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    original_filename: str
    stored_filename: str
    file_type: str
    file_size_bytes: int
    content_sha256: str | None = None
    row_count: int
    column_count: int
    quality_score: float | None
    created_at: datetime
    updated_at: datetime


class DatasetList(BaseModel):
    items: list[DatasetRead]
    total: int
    limit: int
    offset: int


class DatasetPreview(BaseModel):
    """First rows of the stored file for display. Cells are strings (or null for missing) and truncated."""

    columns: list[str]
    rows: list[list[str | None]]
    total_rows: int
    shown_rows: int
