"""Assembles the unified FinalReport from already-computed pieces. Pure: no DB, no LLM.

The frontend never recomputes anything; every number in the report comes from the reliability,
sensitivity and curve engines (Phase 4) and is merely arranged here.
"""

from collections import Counter
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from app.schemas.analysis import AnalysisPlan, AnalysisResult
from app.schemas.audit import AuditVerdict, CheckStatus
from app.schemas.reliability import (
    ReliabilityReport,
    SensitivityReport,
    SpecificationCurve,
)
from app.schemas.report import (
    AuditOverview,
    CountedText,
    DatasetSummary,
    FinalReport,
    Headline,
    SupportingRuns,
)
from app.services.plain_answer import build_plain_answer
from app.services.reliability import DISCLAIMER
from app.services.run_records import RunRecord, conclusion_of

_LEVEL_LABEL = {
    "VERY_HIGH": "very high", "HIGH": "high", "MODERATE": "moderate", "LOW": "low", "VERY_LOW": "very low",
}  # fmt: skip
_FACTOR_LABEL = {
    "covariates": "the choice of covariates",
    "outlier_strategy": "outlier handling",
    "standard_error": "the standard-error type",
    "model": "the model specification",
}


def supporting_runs(records: Sequence[RunRecord], report: ReliabilityReport) -> SupportingRuns:
    dom = report.dominant_conclusion
    ids = [r.run_id for r in records if r.is_valid and dom is not None and conclusion_of(r.result) == dom]
    share = round(100 * len(ids) / report.valid_runs, 2) if report.valid_runs else None
    return SupportingRuns(conclusion=dom, count=len(ids), share=share, run_ids=ids)


def summarize_audits(audits: Sequence[Any], top_n: int = 5) -> AuditOverview:
    """`audits` are AuditResult rows (or anything with the same attributes)."""
    verdicts = Counter(AuditVerdict(a.verdict).value for a in audits)
    n = len(audits)
    passed = verdicts[AuditVerdict.PASS.value] + verdicts[AuditVerdict.PASS_WITH_WARNING.value]

    def top(texts: list[str]) -> list[CountedText]:
        return [CountedText(text=t, count=c) for t, c in Counter(texts).most_common(top_n)]

    return AuditOverview(
        audited_runs=n,
        verdicts={v.value: verdicts[v.value] for v in AuditVerdict},
        pass_rate=round(100 * passed / n, 2) if n else 0.0,
        llm_reviews=dict(Counter(a.llm_status for a in audits)),
        reproducibility=dict(Counter(a.reproducibility.get("status", "unknown") for a in audits)),
        top_failure_reasons=top([r.split(":", 1)[0] + (":" + r.split(":", 1)[1][:120] if ":" in r else "") for a in audits for r in a.failure_reasons]),
        top_warnings=top([w[:160] for a in audits for w in a.warnings]),
    )


def headline_summary(report: ReliabilityReport, support: SupportingRuns) -> str:
    level = _LEVEL_LABEL[report.classification.value]
    if report.valid_runs == 0:
        return (
            f"None of the {report.total_runs} analytical specifications produced a valid result, so the "
            f"conclusion could not be assessed. Reliability: {level} ({report.reliability_score:.1f}/100)."
        )
    e = report.effect
    parts = [
        f"{support.count} of {report.valid_runs} valid specifications ({support.share:.0f}%) support the "
        f"conclusion: {report.dominant_conclusion.value}."
        + (" (The leading conclusions were tied; the least committal is reported.)" if report.dominant_conclusion_tie else ""),
        f"The effect ({e.effect_measure.replace('_', ' ')}) ranges from {e.minimum:.3g} to {e.maximum:.3g} "
        f"(median {e.median:.3g}).",
    ]
    if report.invalid_runs:
        parts.append(f"{report.invalid_runs} of {report.total_runs} specifications were excluded as invalid.")
    if report.main_sensitivity_factor:
        parts.append(f"Results vary most with {_FACTOR_LABEL[report.main_sensitivity_factor]}.")
    parts.append(f"Reliability: {level} ({report.reliability_score:.1f}/100; prototype metric).")
    return " ".join(parts)


def build_headline(
    report: ReliabilityReport,
    support: SupportingRuns,
    primary_result: AnalysisResult | None = None,
    sensitivity: SensitivityReport | None = None,
) -> Headline:
    e = report.effect
    return Headline(
        reliability_score=report.reliability_score,
        reliability_level=report.classification.value,
        dominant_conclusion=report.dominant_conclusion,
        conclusion_stability=report.conclusion_stability,
        significance_stability=report.significance_stability,
        total_runs=report.total_runs,
        valid_runs=report.valid_runs,
        supporting_runs=support.count,
        effect_measure=e.effect_measure if e else None,
        effect_min=e.minimum if e else None,
        effect_max=e.maximum if e else None,
        effect_median=e.median if e else None,
        main_sensitivity_factor=report.main_sensitivity_factor,
        summary=headline_summary(report, support),
        plain_answer=build_plain_answer(
            result=primary_result, report=report, supporting_runs=support.count, sensitivity=sensitivity
        ),
    )


def build_final_report(
    *,
    analysis_id: UUID,
    job_id: UUID | None,
    question: str,
    dataset: DatasetSummary,
    plan: AnalysisPlan,
    primary_result: AnalysisResult | None,
    records: Sequence[RunRecord],
    reliability: ReliabilityReport,
    sensitivity: SensitivityReport,
    curve: SpecificationCurve,
    audits: Sequence[Any],
    reproducibility: dict[str, Any],
    generated_at: datetime | None = None,
) -> FinalReport:
    support = supporting_runs(records, reliability)
    return FinalReport(
        analysis_id=analysis_id,
        job_id=job_id,
        generated_at=generated_at or datetime.now(timezone.utc),
        question=question,
        dataset=dataset,
        plan=plan,
        primary_result=primary_result,
        headline=build_headline(reliability, support, primary_result, sensitivity),
        reliability=reliability,
        supporting_runs=support,
        audit=summarize_audits(audits),
        sensitivity=sensitivity,
        specification_curve=curve,
        reproducibility=reproducibility,
        disclaimer=DISCLAIMER,
    )
