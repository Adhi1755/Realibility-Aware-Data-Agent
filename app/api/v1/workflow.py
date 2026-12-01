from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Query, Response, status

from app.api.deps import CurrentUser, ProvenanceServiceDep, WorkflowServiceDep
from app.schemas.analysis import AnalysisStatus
from app.schemas.common import ErrorResponse
from app.schemas.report import FinalReport, Provenance
from app.schemas.workflow import (
    AnalysisSummaryList,
    JobList,
    RerunRequest,
    RunWorkflowRequest,
    WorkflowStatusRead,
)

router = APIRouter(prefix="/analyses", tags=["workflow"])
reports_router = APIRouter(prefix="/analyses", tags=["reports"])

_ERR = {404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}}


@router.get("", response_model=AnalysisSummaryList, summary="List analyses (history)")
async def list_analyses(
    service: WorkflowServiceDep,
    user: CurrentUser,
    dataset_id: UUID | None = None,
    status_filter: Annotated[AnalysisStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """Newest first, with workflow state and (when available) the reliability score and level."""
    items, total = await service.list_analyses(dataset_id, status_filter, limit, offset, owner_id=user.id)
    return AnalysisSummaryList(items=items, total=total, limit=limit, offset=offset)


@router.post(
    "/{analysis_id}/run",
    response_model=WorkflowStatusRead,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Run the complete RADA workflow",
    responses={200: {"model": WorkflowStatusRead, "description": "Returned instead of 202 when `wait` is true."}, **_ERR},
)
async def run_workflow(
    analysis_id: UUID,
    service: WorkflowServiceDep,
    response: Response,
    request: Annotated[RunWorkflowRequest | None, Body()] = None,
):
    """Plan (if needed) → primary analysis → 20-30 specifications → audit → reliability report.

    Returns immediately with the job id and status; poll `GET /analyses/{id}/status`, then fetch
    `GET /analyses/{id}/report`.
    """
    request = request or RunWorkflowRequest()
    result = await service.start_run(analysis_id, request)
    if request.wait:
        response.status_code = status.HTTP_200_OK
    return result


@router.post(
    "/{analysis_id}/rerun",
    response_model=WorkflowStatusRead,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Reproduce a completed workflow",
    responses={200: {"model": WorkflowStatusRead}, **_ERR},
)
async def rerun_workflow(
    analysis_id: UUID,
    service: WorkflowServiceDep,
    response: Response,
    request: Annotated[RerunRequest | None, Body()] = None,
):
    """Re-executes the workflow with the stored plan, configuration and seed, then compares with the previous
    report (see `comparison` on the job)."""
    request = request or RerunRequest()
    result = await service.rerun(analysis_id, request)
    if request.wait:
        response.status_code = status.HTTP_200_OK
    return result


@router.post("/{analysis_id}/cancel", response_model=WorkflowStatusRead, summary="Cancel the active workflow", responses=_ERR)
async def cancel_workflow(analysis_id: UUID, service: WorkflowServiceDep):
    return await service.cancel(analysis_id)


@router.get("/{analysis_id}/status", response_model=WorkflowStatusRead, summary="Workflow status and progress", responses=_ERR)
async def get_analysis_status(analysis_id: UUID, service: WorkflowServiceDep):
    return await service.status(analysis_id)


@router.get("/{analysis_id}/jobs", response_model=JobList, summary="Workflow job history", responses=_ERR)
async def list_jobs(
    analysis_id: UUID,
    service: WorkflowServiceDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    items, total = await service.list_jobs(analysis_id, limit, offset)
    return JobList(items=items, total=total, limit=limit, offset=offset)


@reports_router.get("/{analysis_id}/report", response_model=FinalReport, summary="Unified reliability report", responses=_ERR)
async def get_report(analysis_id: UUID, service: WorkflowServiceDep):
    """The single document a frontend needs: headline numbers, reliability score/level, audit summary,
    sensitivity and specification-curve data. All values are computed by the backend."""
    return await service.latest_report(analysis_id)


@reports_router.get("/{analysis_id}/provenance", response_model=Provenance, summary="Complete analytical lineage", responses=_ERR)
async def get_provenance(analysis_id: UUID, service: ProvenanceServiceDep):
    return await service.get(analysis_id)
