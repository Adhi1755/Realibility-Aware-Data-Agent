from fastapi import APIRouter, Request, status

from app.api.deps import AuthServiceDep, CurrentUser
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserRead
from app.schemas.common import ErrorResponse

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"model": ErrorResponse}, 422: {"model": ErrorResponse}, 429: {"model": ErrorResponse}},
)
async def register(payload: RegisterRequest, request: Request, service: AuthServiceDep):
    """Create an account and sign it in. The first account also adopts datasets uploaded before accounts existed."""
    client = request.client.host if request.client else "unknown"
    return await service.register(payload, client)


@router.post("/login", response_model=TokenResponse, responses={401: {"model": ErrorResponse}, 429: {"model": ErrorResponse}})
async def login(payload: LoginRequest, request: Request, service: AuthServiceDep):
    """Exchange email and password for a bearer token. Repeated failures are throttled (429)."""
    client = request.client.host if request.client else "unknown"
    return await service.login(payload.email, payload.password, client)


@router.get("/me", response_model=UserRead, responses={401: {"model": ErrorResponse}})
async def me(user: CurrentUser):
    return user
