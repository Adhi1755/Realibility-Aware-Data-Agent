from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status

from app.api.deps import QueryServiceDep
from app.schemas.common import ErrorResponse
from app.schemas.query import (
    AskRequest,
    AskResponse,
    DirectQueryRequest,
    ExecutionList,
    ExecutionRead,
    ProvenanceGraph,
    QueryRerunRequest,
    QueryRerunResponse,
)

router = APIRouter(tags=["queries"])
_NOT_FOUND = {404: {"model": ErrorResponse}}


@router.post("/datasets/{dataset_id}/ask", response_model=AskResponse, responses={**_NOT_FOUND, 504: {"model": ErrorResponse}})
async def ask_dataset(dataset_id: UUID, body: AskRequest, service: QueryServiceDep):
    """Interpret a question and, if it is a descriptive question, compute, independently verify and record the answer.
    `route=inferential` means the caller should start the full reliability workflow instead."""
    return await service.ask(dataset_id, body.question)


@router.post("/datasets/{dataset_id}/queries", response_model=ExecutionRead, status_code=status.HTTP_201_CREATED, responses=_NOT_FOUND)
async def run_direct_query(dataset_id: UUID, body: DirectQueryRequest, service: QueryServiceDep):
    """Execute an explicit structured plan (invalid plans are recorded with status `unsupported` and the exact issues)."""
    return await service.execute_direct(dataset_id, body.plan, body.question)


@router.get("/datasets/{dataset_id}/queries", response_model=ExecutionList, responses=_NOT_FOUND)
async def list_queries(
    dataset_id: UUID, service: QueryServiceDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50, offset: Annotated[int, Query(ge=0)] = 0,
):
    items, total = await service.list_for_dataset(dataset_id, limit, offset)
    return ExecutionList(items=items, total=total, limit=limit, offset=offset)


@router.get("/queries/{execution_id}", response_model=ExecutionRead, responses=_NOT_FOUND)
async def get_query(execution_id: UUID, service: QueryServiceDep):
    return await service.get(execution_id)


@router.get("/queries/{execution_id}/graph", response_model=ProvenanceGraph, responses=_NOT_FOUND)
async def get_query_graph(execution_id: UUID, service: QueryServiceDep):
    return await service.graph(execution_id)


@router.post("/queries/{execution_id}/rerun", response_model=QueryRerunResponse, responses=_NOT_FOUND)
async def rerun_query(execution_id: UUID, service: QueryServiceDep, body: QueryRerunRequest | None = None):
    """Re-execute a stored plan. Same dataset fingerprint → reproduction check; different → new result on new data."""
    return await service.rerun(execution_id, body.against_dataset_id if body else None)
