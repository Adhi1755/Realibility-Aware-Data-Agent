"""Plain, DB-free view of a run used by the audit/reliability calculations (keeps them pure and testable)."""

from dataclasses import dataclass, field
from uuid import UUID

from app.schemas.analysis import AnalysisResult, RunStatus
from app.schemas.audit import AuditVerdict
from app.schemas.reliability import Conclusion
from app.schemas.specification import AnalysisSpecification

DIMENSIONS = ("covariates", "outlier_strategy", "standard_error", "model")
VALID_VERDICTS = (AuditVerdict.PASS, AuditVerdict.PASS_WITH_WARNING)


@dataclass(frozen=True)
class RunRecord:
    run_id: UUID
    run_index: int
    is_baseline: bool
    run_status: RunStatus
    spec: AnalysisSpecification
    result: AnalysisResult | None
    verdict: AuditVerdict | None  # None = not audited
    reasons: list[str] = field(default_factory=list)  # why the run is invalid

    @property
    def is_valid(self) -> bool:
        """Valid = executed, produced a result, and passed the audit (with or without warnings)."""
        return self.result is not None and self.verdict in VALID_VERDICTS


def conclusion_of(result: AnalysisResult) -> Conclusion:
    if not result.significant:
        return Conclusion.INSIGNIFICANT
    if result.effect_estimate > 0:
        return Conclusion.POSITIVE
    if result.effect_estimate < 0:
        return Conclusion.NEGATIVE
    return Conclusion.INSIGNIFICANT


def covariate_label(spec: AnalysisSpecification) -> str:
    return "+".join(sorted(spec.covariates)) or "none"


def choice_labels(spec: AnalysisSpecification) -> dict[str, str]:
    """The analytical choices of a specification, one label per sensitivity dimension."""
    return {
        "covariates": covariate_label(spec),
        "outlier_strategy": spec.outlier_strategy.value,
        "standard_error": spec.standard_error.value,
        "model": spec.model.value,
    }
