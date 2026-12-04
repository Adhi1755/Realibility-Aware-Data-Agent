from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import get_logger, request_id_ctx

logger = get_logger(__name__)


class AppError(Exception):
    """Base class for expected, client-facing errors."""

    status_code = 500
    code = "internal_error"

    def __init__(self, message: str, details: Any | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details
        self.context: dict[str, Any] | None = None  # extra error fields, e.g. analysis_id


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class UnauthorizedError(AppError):
    status_code = 401
    code = "unauthorized"


class ServiceUnavailableError(AppError):
    status_code = 503
    code = "service_unavailable"


class TooManyRequestsError(AppError):
    status_code = 429
    code = "too_many_requests"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class UnsupportedFileTypeError(AppError):
    status_code = 415
    code = "unsupported_file_type"


class FileTooLargeError(AppError):
    status_code = 413
    code = "file_too_large"


class InvalidFileError(AppError):
    status_code = 422
    code = "invalid_file"


class EmptyDatasetError(AppError):
    status_code = 422
    code = "empty_dataset"


class PlanValidationError(AppError):
    """The analysis plan is inconsistent with the dataset or the chosen method."""

    status_code = 422
    code = "invalid_analysis_plan"


class AnalysisExecutionError(AppError):
    """The data cannot support the requested analysis (too few rows, zero variance, ...)."""

    status_code = 422
    code = "analysis_execution_failed"


class MultiverseConfigError(AppError):
    """The requested multiverse configuration is invalid or cannot be satisfied."""

    status_code = 422
    code = "invalid_multiverse_config"


class InsufficientSpecificationsError(AppError):
    status_code = 422
    code = "insufficient_specifications"


class InvalidTransformError(AppError):
    """The submitted transformation is malformed or does not fit the dataset."""

    status_code = 422
    code = "invalid_transformation"


class TransformBlockedError(AppError):
    """The transformation would lose data or needs an approval that was not given."""

    status_code = 422
    code = "transformation_blocked"


class DataNotReadyError(AppError):
    """The requested analysis cannot run safely on the current working dataset."""

    status_code = 422
    code = "data_not_ready"


class DatasetTooLargeError(AppError):
    status_code = 413
    code = "dataset_too_large"


class LLMError(AppError):
    """The LLM provider failed or returned unusable output."""

    status_code = 502
    code = "llm_error"


class LLMNotConfiguredError(AppError):
    status_code = 503
    code = "llm_not_configured"


class DatasetFileMissingError(AppError):
    status_code = 500
    code = "dataset_file_missing"


def _error_response(
    status_code: int, code: str, message: str, details: Any | None = None, context: dict[str, Any] | None = None
) -> JSONResponse:
    body: dict[str, Any] = {"error": {"code": code, "message": message}}
    if details is not None:
        body["error"]["details"] = details
    if context:
        body["error"].update(context)
    request_id = request_id_ctx.get()
    if request_id:
        body["request_id"] = request_id
    return JSONResponse(status_code=status_code, content=body)


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        logger.warning(
            "app_error", extra={"code": exc.code, "status_code": exc.status_code, "detail": exc.message}
        )
        response = _error_response(exc.status_code, exc.code, exc.message, exc.details, exc.context)
        if exc.status_code == 401:
            response.headers["WWW-Authenticate"] = "Bearer"
        return response

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {"location": list(err["loc"]), "message": err["msg"], "type": err["type"]}
            for err in exc.errors()
        ]
        return _error_response(422, "validation_error", "Request validation failed.", details)

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return _error_response(exc.status_code, "http_error", str(exc.detail))

    @app.exception_handler(SQLAlchemyError)
    async def handle_db_error(request: Request, exc: SQLAlchemyError) -> JSONResponse:
        logger.exception("database_error")
        return _error_response(500, "database_error", "A database error occurred.")

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled_exception")
        return _error_response(500, "internal_error", "An unexpected error occurred.")
