from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Query, status

from app.api.deps import ReadinessServiceDep
from app.schemas.common import ErrorResponse
from app.schemas.readiness import (
    ApplyResult,
    BulkApplyResult,
    DecisionRequest,
    InspectRows,
    ReadinessReport,
    RowsPage,
    TaskSpec,
    TransformationRead,
    TransformPreview,
    TransformRequest,
)

router = APIRouter(prefix="/datasets/{dataset_id}/readiness", tags=["readiness"])
_ERR = {404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}}


def _task(task_type: str | None, target: str | None, predictors: list[str], time_column: str | None) -> TaskSpec | None:
    if task_type is None:
        return None
    return TaskSpec(type=task_type, target=target, predictors=predictors, time_column=time_column)  # type: ignore[arg-type]


TaskType = Annotated[Literal["eda", "correlation", "regression", "classification", "time_series"] | None, Query(description="Judge readiness for this analysis.")]


@router.get("", response_model=ReadinessReport, responses=_ERR)
async def get_readiness(
    dataset_id: UUID, service: ReadinessServiceDep, task_type: TaskType = None, target: str | None = None,
    predictors: Annotated[list[str], Query(max_length=200)] = [], time_column: str | None = None,  # noqa: B006
):
    """Overview, per-column profile with type recommendations, issues, readiness status and history of the working dataset."""
    return await service.report(dataset_id, _task(task_type, target, predictors, time_column))


@router.post("/rerun", response_model=ReadinessReport, responses=_ERR)
async def rerun_profiling(dataset_id: UUID, service: ReadinessServiceDep, task_type: TaskType = None, target: str | None = None,
                          predictors: Annotated[list[str], Query(max_length=200)] = [], time_column: str | None = None):  # noqa: B006
    """Re-profile the working dataset and refresh the stored profile / quality score."""
    return await service.rerun(dataset_id, _task(task_type, target, predictors, time_column))


@router.get("/rows", response_model=RowsPage, responses=_ERR)
async def get_rows(dataset_id: UUID, service: ReadinessServiceDep, view: Literal["working", "original"] = "working",
                   page: Annotated[int, Query(ge=1)] = 1, page_size: Annotated[int, Query(ge=1, le=200)] = 50):
    """One page of rows. `original` shows the raw text exactly as in the file; flags mark null / empty / whitespace / marker cells."""
    return await service.rows(dataset_id, view, page, page_size)


@router.get("/inspect", response_model=InspectRows, responses=_ERR)
async def inspect_rows(dataset_id: UUID, service: ReadinessServiceDep, kind: Literal["duplicates", "outliers"], column: str | None = None,
                       method: Literal["iqr", "zscore"] = "iqr", threshold: Annotated[float | None, Query(gt=0, le=10)] = None):
    return await service.inspect(dataset_id, kind, column, method, threshold)


@router.post("/transformations/preview", response_model=TransformPreview, responses=_ERR)
async def preview_transformation(dataset_id: UUID, body: TransformRequest, service: ReadinessServiceDep):
    """Dry run: nothing is changed. Shows converted / failed / new-missing counts, blocking reasons and a before-after sample."""
    return await service.preview(dataset_id, body.spec)


@router.post("/transformations", response_model=ApplyResult, status_code=status.HTTP_201_CREATED, responses=_ERR)
async def apply_transformation(dataset_id: UUID, body: TransformRequest, service: ReadinessServiceDep):
    """Apply an approved transformation to the working dataset. 422 `transformation_blocked` when failed conversions are unresolved or approval is missing."""
    return await service.apply(dataset_id, body.spec, body.source)


@router.post("/transformations/apply-safe", response_model=BulkApplyResult, responses=_ERR)
async def apply_safe(dataset_id: UUID, service: ReadinessServiceDep):
    """Apply every high-confidence, lossless conversion. Everything else is returned as `skipped` for review."""
    return await service.apply_safe(dataset_id)


@router.post("/transformations/undo", response_model=ReadinessReport, responses=_ERR)
async def undo_transformation(dataset_id: UUID, service: ReadinessServiceDep):
    return await service.undo(dataset_id)


@router.post("/reset", response_model=ReadinessReport, responses=_ERR)
async def reset_working_dataset(dataset_id: UUID, service: ReadinessServiceDep):
    """Return to the original upload (which is never modified); history is kept as an audit trail."""
    return await service.reset(dataset_id)


@router.post("/decisions", response_model=ReadinessReport, responses=_ERR)
async def record_decision(dataset_id: UUID, body: DecisionRequest, service: ReadinessServiceDep):
    """Ignore a recommendation, keep the original type, or clear an earlier decision."""
    return await service.decide(dataset_id, body.column, body.decision)


@router.get("/history", response_model=list[TransformationRead], responses=_ERR)
async def get_history(dataset_id: UUID, service: ReadinessServiceDep):
    return await service.history(dataset_id)


@router.get("/research-record", response_model=dict[str, Any], responses=_ERR)
async def get_research_record(dataset_id: UUID, service: ReadinessServiceDep):
    """Detected mismatches, recommendations, user decisions, conversion success rates and before/after quality metrics."""
    return await service.research_record(dataset_id)
