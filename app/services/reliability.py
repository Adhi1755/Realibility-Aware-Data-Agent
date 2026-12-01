"""RADA prototype reliability engine. Pure and deterministic: no DB, no LLM, no randomness.

NOT scientifically validated. It is a transparent, configurable summary of how stable a conclusion
is across defensible analytical specifications.
"""

import math
from collections import Counter
from collections.abc import Sequence
from statistics import mean, median
from uuid import UUID

from scipy import stats

from app.schemas.audit import AuditVerdict
from app.schemas.reliability import (
    AuditStats,
    Conclusion,
    ConclusionCounts,
    EffectSummary,
    ReliabilityClass,
    ReliabilityConfig,
    ReliabilityReport,
    ScoreComponent,
    SensitivityReport,
)
from app.schemas.analysis import RunStatus
from app.services.run_records import RunRecord, conclusion_of

DISCLAIMER = (
    "The RADA reliability score is a prototype metric. It is not scientifically validated and does not "
    "establish that a conclusion is true; it summarises agreement across the analytical specifications that were run."
)

FORMULA = (
    "score = w_c*C + w_s*S + w_e*E + w_a*A + w_q*Q, every component on a 0-100 scale and weights summing to 1.\n"
    "C conclusion agreement = share of VALID runs with the dominant conclusion (positive / negative / insignificant).\n"
    "S significance stability = share of VALID runs on the majority side of 'significant at alpha'.\n"
    "E effect stability = 100 x max(0, 1 - D/cap), D = std(effect estimates) / max(|median estimate|, median implied standard error).\n"
    "A audit pass rate = share of ALL runs whose audit verdict is PASS or PASS_WITH_WARNING.\n"
    "Q data quality = the dataset's deterministic quality score (0-100).\n"
    "VALID = executed, has a result, and audit verdict PASS / PASS_WITH_WARNING. Rejected and failed runs are "
    "excluded from C, S and E. With no valid runs the score is 0."
)

LOW_POWER_SAMPLE = 50  # below this many observations a warning explains that agreement is weak evidence

# Tie-break for the dominant conclusion: the least committal claim wins ties.
_TIE_ORDER = (Conclusion.INSIGNIFICANT, Conclusion.NEGATIVE, Conclusion.POSITIVE)
_LABELS = (
    ("conclusion_agreement", "Conclusion agreement"),
    ("significance_stability", "Significance stability"),
    ("effect_stability", "Effect stability"),
    ("audit_pass_rate", "Audit pass rate"),
    ("data_quality", "Data quality"),
)


def classify(score: float) -> ReliabilityClass:
    """Classify a score (already rounded to 2 decimals): 90+ VERY_HIGH, 75+ HIGH, 60+ MODERATE, 40+ LOW."""
    if score >= 90:
        return ReliabilityClass.VERY_HIGH
    if score >= 75:
        return ReliabilityClass.HIGH
    if score >= 60:
        return ReliabilityClass.MODERATE
    if score >= 40:
        return ReliabilityClass.LOW
    return ReliabilityClass.VERY_LOW


def _implied_se(r) -> float | None:
    ci = r.confidence_interval
    z = stats.norm.ppf(1 - (1 - ci.level) / 2)
    width = ci.upper - ci.lower
    if not (math.isfinite(width) and z > 0):
        return None
    return width / (2 * z)


def _effect_summary(valid: Sequence[RunRecord]) -> EffectSummary:
    eff = [r.result.effect_estimate for r in valid]
    mu = mean(eff)
    std = math.sqrt(sum((x - mu) ** 2 for x in eff) / (len(eff) - 1)) if len(eff) > 1 else 0.0
    ses = [s for s in (_implied_se(r.result) for r in valid) if s is not None]
    med_se = median(ses) if ses else None
    dispersion = std / med_se if med_se and med_se > 0 else None
    # Scale for judging spread: the larger of the typical effect size and its typical standard error. When the effect is
    # clear (|median| >> SE) the spread is relative to the effect, so harmless changes in magnitude are not punished as
    # if they were noise; when the effect is near zero it falls back to standard errors.
    scale = max(abs(median(eff)), med_se or 0.0)
    relative = std / scale if scale > 1e-12 else None
    return EffectSummary(
        effect_measure=valid[0].result.effect_measure,
        minimum=min(eff),
        maximum=max(eff),
        mean=mu,
        median=median(eff),
        std=std,
        range=max(eff) - min(eff),
        coefficient_of_variation=std / abs(mu) if abs(mu) > 1e-12 else None,
        median_standard_error=med_se,
        dispersion_in_standard_errors=dispersion,
        effect_scale=scale if scale > 1e-12 else None,
        relative_dispersion=relative,
    )


def _effect_stability(e: EffectSummary, cap: float) -> float:
    if e.relative_dispersion is None:
        return 100.0 if e.std <= 1e-12 else 0.0
    return 100.0 * max(0.0, 1.0 - e.relative_dispersion / cap)


def compute_reliability(
    analysis_id: UUID,
    records: Sequence[RunRecord],
    data_quality_score: float,
    config: ReliabilityConfig | None = None,
    sensitivity: SensitivityReport | None = None,
) -> ReliabilityReport:
    cfg = config or ReliabilityConfig()
    total = len(records)
    valid = [r for r in records if r.is_valid]
    warnings: list[str] = []

    passed = sum(r.verdict is AuditVerdict.PASS for r in records)
    warned = sum(r.verdict is AuditVerdict.PASS_WITH_WARNING for r in records)
    failed_audit = sum(r.verdict is AuditVerdict.FAIL for r in records)
    unaudited = sum(r.verdict is None for r in records)
    pass_rate = 100.0 * (passed + warned) / total if total else 0.0
    if unaudited:
        warnings.append(f"{unaudited} run(s) have not been audited and count as invalid.")

    counts = Counter(conclusion_of(r.result) for r in valid)
    conclusions = ConclusionCounts(
        positive=counts[Conclusion.POSITIVE], negative=counts[Conclusion.NEGATIVE],
        insignificant=counts[Conclusion.INSIGNIFICANT],
    )  # fmt: skip

    dominant: Conclusion | None = None
    tie = False
    conclusion_stability = significance_stability = None
    effect: EffectSummary | None = None
    if valid:
        top = max(counts.values())
        leaders = [c for c in _TIE_ORDER if counts[c] == top]
        dominant, tie = leaders[0], len(leaders) > 1
        conclusion_stability = 100.0 * top / len(valid)
        n_sig = sum(r.result.significant for r in valid)
        significance_stability = 100.0 * max(n_sig, len(valid) - n_sig) / len(valid)
        effect = _effect_summary(valid)
        if dominant is Conclusion.INSIGNIFICANT:
            lows = median(r.result.confidence_interval.lower for r in valid)
            highs = median(r.result.confidence_interval.upper for r in valid)
            warnings.append(
                "Most specifications found no significant effect. That is absence of evidence, not evidence of no effect: "
                f"the typical confidence interval runs from {lows:.3g} to {highs:.3g}, and a larger sample might detect an effect. "
                "Agreement across specifications cannot show that a study had enough statistical power."
            )
        median_n = median(r.result.sample_size for r in valid)
        if median_n < LOW_POWER_SAMPLE:
            warnings.append(
                f"Small sample (median n={median_n:g}): all specifications share the same few observations, "
                "so agreement between them says little about whether the result would hold in new data."
            )
        if len(valid) < 5:
            warnings.append(f"Only {len(valid)} valid run(s); stability estimates are weak.")
        if tie:
            warnings.append("Two or more conclusions are tied; the least committal one is reported as dominant.")
    else:
        warnings.append("No valid runs: the conclusion cannot be assessed and the score is 0.")

    values = {
        "conclusion_agreement": conclusion_stability or 0.0,
        "significance_stability": significance_stability or 0.0,
        "effect_stability": _effect_stability(effect, cfg.effect_dispersion_cap) if effect else 0.0,
        "audit_pass_rate": pass_rate if valid else 0.0,
        "data_quality": min(100.0, max(0.0, data_quality_score)) if valid else 0.0,
    }
    explanations = {
        "conclusion_agreement": "Share of valid runs agreeing with the dominant conclusion.",
        "significance_stability": "Share of valid runs on the majority side of significance.",
        "effect_stability": f"Spread of estimates relative to the effect size or its standard error, whichever is larger (0 at {cfg.effect_dispersion_cap:g} or more).",
        "audit_pass_rate": "Share of all runs that passed the audit.",
        "data_quality": "Deterministic data-quality score of the dataset.",
    }
    components: list[ScoreComponent] = []
    raw_score = 0.0
    for key, label in _LABELS:
        w = getattr(cfg, key)
        raw_score += w * values[key]
        components.append(
            ScoreComponent(
                name=label, value=round(values[key], 2), weight=w, points=round(w * values[key], 2),
                explanation=explanations[key],
            )
        )  # fmt: skip
    score = round(raw_score, 2) if valid else 0.0

    return ReliabilityReport(
        analysis_id=analysis_id,
        total_runs=total,
        valid_runs=len(valid),
        invalid_runs=total - len(valid),
        failed_runs=sum(r.run_status is RunStatus.FAILED for r in records),
        rejected_runs=sum(r.verdict is AuditVerdict.FAIL and r.run_status is not RunStatus.FAILED for r in records),
        conclusions=conclusions,
        dominant_conclusion=dominant,
        dominant_conclusion_tie=tie,
        conclusion_stability=None if conclusion_stability is None else round(conclusion_stability, 2),
        significance_stability=None if significance_stability is None else round(significance_stability, 2),
        effect=effect,
        audit=AuditStats(passed=passed, passed_with_warning=warned, failed=failed_audit, pass_rate=round(pass_rate, 2)),
        data_quality_score=round(data_quality_score, 2),
        main_sensitivity_factor=sensitivity.main_sensitivity_factor if sensitivity else None,
        components=components,
        reliability_score=score,
        classification=classify(score),
        config=cfg,
        formula=FORMULA,
        warnings=warnings,
        disclaimer=DISCLAIMER,
    )
