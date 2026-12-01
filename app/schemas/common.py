from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
    database: str
    version: str


class ErrorBody(BaseModel):
    code: str
    message: str
    details: list | dict | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody
    request_id: str | None = None


class ReadinessResponse(BaseModel):
    status: str
    checks: dict[str, str]
    llm_configured: bool
    llm_provider: str
    llm_model: str
    version: str
    api_version: str = "v1"
