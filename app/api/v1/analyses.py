from uuid import UUID

from typing import Annotated

from fastapi import APIRouter, Body, Query, Response, status

from app.api.deps import AnalysisServiceDep, AuditServiceDep, MultiverseServiceDep, ReliabilityServiceDep
from app.schemas.analysis import AnalysisCreate, AnalysisRead
from app.core.config import get_settings
from app.core.exceptions import MultiverseConfigError
from app.schemas.audit import AuditRequest, AuditResultList, AuditSummary, AuditVerdict
from app.schemas.common import ErrorResponse
from app.schemas.reliability import ReliabilityConfig, ReliabilityReport, SensitivityReport, SpecificationCurve
from app.services.reliability_service import config_from_settings
from app.schemas.multiverse import (
    AnalysisRunList,
    AnalysisRunRead,
    AnalysisStatusRead,
    MultiverseConfig,
    MultiverseStarted,
    RunStatus,
)

router = APIRouter(prefix="/analyses", tags=["analyses"])


@router.post(
    "",
    response_model=AnalysisRead,
    status_code=status.HTTP_201_CREATED,
    responses={
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        502: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
async def create_analysis(payload: AnalysisCreate, service: AnalysisServiceDep):
    return await service.create_analysis(payload.dataset_id, payload.question, execute=payload.plan_now)


@router.get("/{analysis_id}", response_model=AnalysisRead, responses={404: {"model": ErrorResponse}})
async def get_analysis(analysis_id: UUID, service: AnalysisServiceDep):
    return await service.get_analysis(analysis_id)


@router.post(
    "/{analysis_id}/multiverse",
    response_model=MultiverseStarted,
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        200: {"model": MultiverseStarted, "description": "Returned instead of 202 when `wait` is true."},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
)
async def start_multiverse(
    analysis_id: UUID,
    service: MultiverseServiceDep,
    response: Response,
    config: Annotated[MultiverseConfig | None, Body()] = None,
):
    config = config or MultiverseConfig()
    started = await service.start(analysis_id, config)
    if config.wait:
        response.status_code = status.HTTP_200_OK
    return started


@router.post(
    "/{analysis_id}/multiverse/cancel",
    response_model=AnalysisStatusRead,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
async def cancel_multiverse(analysis_id: UUID, service: MultiverseServiceDep):
    return await service.cancel(analysis_id)


@router.get("/{analysis_id}/runs", response_model=AnalysisRunList, responses={404: {"model": ErrorResponse}})
async def list_runs(
    analysis_id: UUID,
    service: MultiverseServiceDep,
    status_filter: Annotated[RunStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    items, total = await service.list_runs(analysis_id, status_filter, limit, offset)
    return AnalysisRunList(items=items, total=total, limit=limit, offset=offset)



_AUDIT_ERRORS = {404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}}


@router.post("/{analysis_id}/audit", response_model=AuditSummary, responses=_AUDIT_ERRORS)
async def audit_analysis(
    analysis_id: UUID, service: AuditServiceDep, request: Annotated[AuditRequest | None, Body()] = None
):
    """Audit every run (deterministic checks, reproducibility, LLM review). Re-auditing replaces earlier audits."""
    return await service.audit_analysis(analysis_id, request or AuditRequest())


@router.get("/{analysis_id}/audits", response_model=AuditResultList, responses=_AUDIT_ERRORS)
async def list_audits(
    analysis_id: UUID,
    service: ReliabilityServiceDep,
    verdict: AuditVerdict | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    items, total = await service.list_audits(analysis_id, verdict, limit, offset)
    return AuditResultList(items=items, total=total, limit=limit, offset=offset)


def _weights(
    w_conclusion: float | None,
    w_significance: float | None,
    w_effect: float | None,
    w_audit: float | None,
    w_quality: float | None,
    dispersion_cap: float | None,
) -> dict:
    given = {
        "conclusion_agreement": w_conclusion,
        "significance_stability": w_significance,
        "effect_stability": w_effect,
        "audit_pass_rate": w_audit,
        "data_quality": w_quality,
        "effect_dispersion_cap": dispersion_cap,
    }
    return {k: v for k, v in given.items() if v is not None}


@router.get("/{analysis_id}/reliability", response_model=ReliabilityReport, responses=_AUDIT_ERRORS)
async def get_reliability(
    analysis_id: UUID,
    service: ReliabilityServiceDep,
    w_conclusion: Annotated[float | None, Query(ge=0, le=1)] = None,
    w_significance: Annotated[float | None, Query(ge=0, le=1)] = None,
    w_effect: Annotated[float | None, Query(ge=0, le=1)] = None,
    w_audit: Annotated[float | None, Query(ge=0, le=1)] = None,
    w_quality: Annotated[float | None, Query(ge=0, le=1)] = None,
    dispersion_cap: Annotated[float | None, Query(gt=0)] = None,
):
    """Reliability report. Optional query parameters override the configured weights (all five must then sum to 1)."""
    overrides = _weights(w_conclusion, w_significance, w_effect, w_audit, w_quality, dispersion_cap)
    config = None
    if overrides:
        base = config_from_settings(get_settings()).model_dump()
        try:
            config = ReliabilityConfig(**{**base, **overrides})
        except ValueError as exc:
            raise MultiverseConfigError(f"Invalid reliability weights: {exc}") from exc
    return await service.reliability(analysis_id, config)


@router.get("/{analysis_id}/sensitivity", response_model=SensitivityReport, responses=_AUDIT_ERRORS)
async def get_sensitivity(analysis_id: UUID, service: ReliabilityServiceDep):
    return await service.sensitivity(analysis_id)


@router.get("/{analysis_id}/specification-curve", response_model=SpecificationCurve, responses=_AUDIT_ERRORS)
async def get_specification_curve(analysis_id: UUID, service: ReliabilityServiceDep):
    return await service.specification_curve(analysis_id)
