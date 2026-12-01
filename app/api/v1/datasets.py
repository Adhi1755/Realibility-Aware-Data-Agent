from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, Query, Response, UploadFile, status

from app.api.deps import AnalysisServiceDep, DatasetServiceDep
from app.schemas.analysis import AnalysisList
from app.schemas.common import ErrorResponse
from app.schemas.dataset import DatasetList, DatasetPreview, DatasetRead
from app.schemas.profile import DatasetProfileRead

router = APIRouter(prefix="/datasets", tags=["datasets"])

_NOT_FOUND = {404: {"model": ErrorResponse}}


@router.post(
    "/upload",
    response_model=DatasetRead,
    status_code=status.HTTP_201_CREATED,
    responses={
        413: {"model": ErrorResponse},
        415: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
)
async def upload_dataset(service: DatasetServiceDep, file: Annotated[UploadFile, File()]):
    return await service.create_from_upload(file)


@router.get("", response_model=DatasetList)
async def list_datasets(
    service: DatasetServiceDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    items, total = await service.list_datasets(limit, offset)
    return DatasetList(items=items, total=total, limit=limit, offset=offset)


@router.get("/{dataset_id}", response_model=DatasetRead, responses=_NOT_FOUND)
async def get_dataset(dataset_id: UUID, service: DatasetServiceDep):
    return await service.get_dataset(dataset_id)


@router.get("/{dataset_id}/profile", response_model=DatasetProfileRead, responses=_NOT_FOUND)
async def get_dataset_profile(dataset_id: UUID, service: DatasetServiceDep):
    return await service.get_profile(dataset_id)


@router.get("/{dataset_id}/preview", response_model=DatasetPreview, responses=_NOT_FOUND)
async def preview_dataset(dataset_id: UUID, service: DatasetServiceDep, rows: Annotated[int, Query(ge=1, le=200)] = 50):
    """First rows of the stored file (works for CSV and XLSX), cells truncated to 120 characters."""
    return await service.preview(dataset_id, rows)


@router.delete(
    "/{dataset_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response, responses=_NOT_FOUND
)
async def delete_dataset(dataset_id: UUID, service: DatasetServiceDep):
    await service.delete_dataset(dataset_id)


@router.get("/{dataset_id}/analyses", response_model=AnalysisList, responses=_NOT_FOUND)
async def list_dataset_analyses(
    dataset_id: UUID,
    service: AnalysisServiceDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    items, total = await service.list_for_dataset(dataset_id, limit, offset)
    return AnalysisList(items=items, total=total, limit=limit, offset=offset)
