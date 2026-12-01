import asyncio
import uuid

from fastapi import UploadFile
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import ConflictError, NotFoundError
from app.core.logging import get_logger
from app.models import Analysis, AnalysisJob, Dataset, DatasetProfile, DatasetTransformation, QueryExecution
from app.schemas.workflow import WorkflowState
from app.schemas.dataset import DatasetPreview
from app.readiness.working import load_working_dataframe
from app.services.dataset_loader import load_dataframe
from app.services.file_storage import FileStorage
from app.services.profiling import profile_dataframe

logger = get_logger(__name__)


class DatasetService:
    def __init__(self, session: AsyncSession, storage: FileStorage, owner_id: uuid.UUID | None = None) -> None:
        """`owner_id` scopes every lookup to one account (request handlers); None = unscoped (background jobs)."""
        self.session = session
        self.storage = storage
        self.owner_id = owner_id

    def _scope(self) -> list:
        return [] if self.owner_id is None else [Dataset.owner_id == self.owner_id]

    async def create_from_upload(self, upload: UploadFile) -> Dataset:
        display_name, file_type = self.storage.validate_filename(upload.filename)
        stored_name, size = await self.storage.save(upload, file_type)
        try:
            # Parsing and profiling are CPU-bound; keep them off the event loop.
            df = await asyncio.to_thread(load_dataframe, self.storage.path_for(stored_name), file_type)
            profile = await asyncio.to_thread(profile_dataframe, df)

            fingerprint = await asyncio.to_thread(self.storage.sha256, stored_name)
            dataset = Dataset(
                owner_id=self.owner_id,
                original_filename=display_name,
                stored_filename=stored_name,
                content_sha256=fingerprint,
                file_type=file_type,
                file_size_bytes=size,
                row_count=profile.row_count,
                column_count=profile.column_count,
            )
            dataset.profile = DatasetProfile(
                row_count=profile.row_count,
                column_count=profile.column_count,
                duplicate_row_count=profile.duplicate_row_count,
                duplicate_row_pct=profile.duplicate_row_pct,
                missing_cell_count=profile.missing_cell_count,
                missing_cell_pct=profile.missing_cell_pct,
                quality_score=profile.quality_score,
                quality_breakdown=profile.quality_breakdown.model_dump(mode="json"),
                columns=[c.model_dump(mode="json") for c in profile.columns],
            )
            self.session.add(dataset)
            await self.session.commit()
        except BaseException:
            await self.session.rollback()
            self.storage.delete(stored_name)
            raise

        logger.info(
            "dataset_created",
            extra={"dataset_id": str(dataset.id), "rows": dataset.row_count, "columns": dataset.column_count},
        )
        return dataset

    async def list_datasets(self, limit: int, offset: int) -> tuple[list[Dataset], int]:
        total = await self.session.scalar(select(func.count()).select_from(Dataset).where(*self._scope())) or 0
        result = await self.session.scalars(
            select(Dataset)
            .where(*self._scope())
            .options(selectinload(Dataset.profile))
            .order_by(Dataset.created_at.desc(), Dataset.id)
            .limit(limit)
            .offset(offset)
        )
        return list(result), total

    async def get_dataset(self, dataset_id: uuid.UUID) -> Dataset:
        dataset = await self.session.scalar(
            select(Dataset).options(selectinload(Dataset.profile)).where(Dataset.id == dataset_id, *self._scope())
        )
        if dataset is None:
            raise NotFoundError(f"Dataset {dataset_id} not found.")
        return dataset

    async def get_profile(self, dataset_id: uuid.UUID) -> DatasetProfile:
        await self.get_dataset(dataset_id)  # 404 if missing or not the caller's
        profile = await self.session.scalar(
            select(DatasetProfile).where(DatasetProfile.dataset_id == dataset_id)
        )
        if profile is None:
            raise NotFoundError(f"Profile for dataset {dataset_id} not found.")
        return profile

    async def preview(self, dataset_id: uuid.UUID, rows: int) -> DatasetPreview:
        dataset = await self.get_dataset(dataset_id)
        path = self.storage.path_for(dataset.stored_filename)
        if not path.is_file():
            raise NotFoundError("The dataset file is no longer available on the server.")
        df = await asyncio.to_thread(load_working_dataframe, path, dataset.file_type, list(dataset.working_specs or []))
        head = df.head(rows)

        def cell(v: object) -> str | None:
            if v is None or (isinstance(v, float) and v != v):
                return None
            return str(v)[:120]

        return DatasetPreview(
            columns=[str(c) for c in head.columns],
            rows=[[cell(v) for v in row] for row in head.itertuples(index=False, name=None)],
            total_rows=len(df),
            shown_rows=len(head),
        )

    async def delete_dataset(self, dataset_id: uuid.UUID) -> None:
        dataset = await self.get_dataset(dataset_id)
        running = await self.session.scalar(
            select(func.count())
            .select_from(AnalysisJob)
            .join(Analysis, Analysis.id == AnalysisJob.analysis_id)
            .where(
                Analysis.dataset_id == dataset_id,
                AnalysisJob.state.notin_([WorkflowState.COMPLETED, WorkflowState.FAILED, WorkflowState.CANCELLED]),
            )
        )
        if running:
            raise ConflictError(
                f"{running} analysis workflow(s) are still running on this dataset. Cancel or wait for them before deleting it."
            )
        stored_name = dataset.stored_filename
        # Explicit so deletion is consistent even where the database does not enforce ON DELETE CASCADE (SQLite).
        await self.session.execute(delete(QueryExecution).where(QueryExecution.dataset_id == dataset_id))
        await self.session.execute(delete(DatasetTransformation).where(DatasetTransformation.dataset_id == dataset_id))
        await self.session.delete(dataset)
        await self.session.commit()
        # Remove the file only after the DB commit succeeds.
        self.storage.delete(stored_name)
        logger.info("dataset_deleted", extra={"dataset_id": str(dataset_id)})
