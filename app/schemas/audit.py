from datetime import datetime
from enum import Enum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AuditVerdict(str, Enum):
    PASS = "PASS"
    PASS_WITH_WARNING = "PASS_WITH_WARNING"
    FAIL = "FAIL"


VERDICT_SEVERITY = {AuditVerdict.PASS: 0, AuditVerdict.PASS_WITH_WARNING: 1, AuditVerdict.FAIL: 2}


def worst_verdict(*verdicts: AuditVerdict) -> AuditVerdict:
    return max(verdicts, key=lambda v: VERDICT_SEVERITY[v])


class CheckStatus(str, Enum):
    PASSED = "passed"
    FAILED = "failed"
    WARNING = "warning"
    SKIPPED = "skipped"  # not applicable (e.g. result checks for a run that never produced a result)


class AuditCheck(BaseModel):
    name: str
    status: CheckStatus
    message: str


class ReproducibilityStatus(str, Enum):
    VERIFIED = "verified"
    MISMATCH = "mismatch"
    ERROR = "error"  # the re-run raised although the original run succeeded
    SKIPPED = "skipped"


class ReproducibilityCheck(BaseModel):
    status: ReproducibilityStatus
    message: str
    mismatched_fields: list[str] = Field(default_factory=list)
    max_abs_difference: float | None = None


class LLMAuditReview(BaseModel):
    """Structured output the methodological-audit LLM is forced to return."""

    model_config = ConfigDict(extra="forbid")

    verdict: AuditVerdict = Field(
        description="PASS, PASS_WITH_WARNING, or FAIL. Use FAIL only for clear methodological problems."
    )
    methodological_appropriateness: str = Field(description="Is the method appropriate for the question and data types?")
    variable_usage: str = Field(description="Are the target, predictor and covariates used sensibly?")
    statistical_reasoning: str = Field(description="Are the reported statistics and interpretation coherent?")
    warnings: list[str] = Field(description="Concrete concerns; empty if none.")
    summary: str = Field(description="One or two sentences.")


class LLMReviewStatus(str, Enum):
    COMPLETED = "completed"
    SKIPPED = "skipped"  # not requested, or the run already failed deterministically
    UNAVAILABLE = "unavailable"  # LLM not configured, request failed, or malformed output


class AuditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    llm_review: bool = Field(default=True, description="Run the LLM methodological review.")
    reproducibility: bool = Field(default=True, description="Re-run each specification and compare.")


class AuditResultRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    run_id: UUID
    analysis_id: UUID
    verdict: AuditVerdict
    deterministic_verdict: AuditVerdict
    checks: list[AuditCheck]
    reproducibility: ReproducibilityCheck
    llm_status: LLMReviewStatus
    llm_model: str | None
    llm_review: LLMAuditReview | None
    llm_error: str | None
    failure_reasons: list[str]
    warnings: list[str]
    created_at: datetime
    updated_at: datetime


class AuditResultList(BaseModel):
    items: list[AuditResultRead]
    total: int
    limit: int
    offset: int


class AuditSummary(BaseModel):
    analysis_id: UUID
    audited_runs: int
    verdicts: dict[str, int]
    llm_reviews: dict[str, int]
    reproducibility: dict[str, int]
    run_statuses: dict[str, int]
