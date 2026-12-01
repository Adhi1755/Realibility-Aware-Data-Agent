from fastapi import APIRouter, Depends

from app.api.deps import require_resource_access
from app.api.v1 import analyses, auth, datasets, queries, readiness, runs, workflow

api_router = APIRouter()
api_router.include_router(auth.router)

# Everything below needs a signed-in user and only ever serves that user's own data.
_protected = [Depends(require_resource_access)]
for _router in (
    datasets.router, workflow.router, workflow.reports_router, analyses.router, runs.router, queries.router, readiness.router,
):  # fmt: skip
    api_router.include_router(_router, dependencies=_protected)
