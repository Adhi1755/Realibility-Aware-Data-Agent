from uuid import UUID

from fastapi import APIRouter

from app.api.deps import MultiverseServiceDep, ReliabilityServiceDep
from app.schemas.audit import AuditResultRead
from app.schemas.common import ErrorResponse
from app.schemas.multiverse import AnalysisRunRead

router = APIRouter(prefix="/runs", tags=["runs"])


@router.get("/{run_id}", response_model=AnalysisRunRead, responses={404: {"model": ErrorResponse}})
async def get_run(run_id: UUID, service: MultiverseServiceDep):
    return await service.get_run(run_id)


@router.get("/{run_id}/audit", response_model=AuditResultRead, responses={404: {"model": ErrorResponse}})
async def get_run_audit(run_id: UUID, service: ReliabilityServiceDep):
    return await service.get_run_audit(run_id)
