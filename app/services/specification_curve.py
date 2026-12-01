"""Data for a specification-curve chart: valid runs sorted by effect plus a choice-indicator panel."""

from collections.abc import Sequence
from statistics import median
from uuid import UUID

from app.schemas.reliability import (
    CurveChoices,
    CurveDimension,
    CurvePoint,
    CurveSummary,
    ExcludedRun,
    SpecificationCurve,
)
from app.services.run_records import DIMENSIONS, RunRecord, choice_labels, conclusion_of


def _choices(r: RunRecord) -> CurveChoices:
    s = r.spec
    return CurveChoices(
        model=s.model.value,
        covariates=sorted(s.covariates),
        outlier_strategy=s.outlier_strategy.value,
        standard_error=s.standard_error.value,
    )


def build_specification_curve(analysis_id: UUID, records: Sequence[RunRecord]) -> SpecificationCurve:
    valid = sorted((r for r in records if r.is_valid), key=lambda r: (r.result.effect_estimate, r.run_index))
    points = [
        CurvePoint(
            rank=i,
            run_id=r.run_id,
            run_index=r.run_index,
            is_baseline=r.is_baseline,
            effect=r.result.effect_estimate,
            ci_lower=r.result.confidence_interval.lower,
            ci_upper=r.result.confidence_interval.upper,
            p_value=r.result.p_value,
            significant=r.result.significant,
            direction=r.result.direction.value,
            conclusion=conclusion_of(r.result),
            sample_size=r.result.sample_size,
            audit_verdict=r.verdict.value,
            choices=_choices(r),
        )
        for i, r in enumerate(valid, start=1)
    ]
    excluded = [
        ExcludedRun(
            run_id=r.run_id,
            run_index=r.run_index,
            run_status=r.run_status.value,
            audit_verdict=r.verdict.value if r.verdict else None,
            reasons=r.reasons,
            choices=_choices(r),
        )
        for r in sorted((r for r in records if not r.is_valid), key=lambda r: r.run_index)
    ]
    dimensions = [
        CurveDimension(dimension=d, levels=sorted({choice_labels(r.spec)[d] for r in valid})) for d in DIMENSIONS
    ]
    effects = [p.effect for p in points]
    return SpecificationCurve(
        analysis_id=analysis_id,
        effect_measure=valid[0].result.effect_measure if valid else None,
        alpha=valid[0].result.alpha if valid else None,
        points=points,
        excluded=excluded,
        dimensions=dimensions,
        summary=CurveSummary(
            valid_runs=len(points),
            excluded_runs=len(excluded),
            effect_min=min(effects) if effects else None,
            effect_max=max(effects) if effects else None,
            effect_median=median(effects) if effects else None,
            share_significant=sum(p.significant for p in points) / len(points) if points else None,
        ),
    )
