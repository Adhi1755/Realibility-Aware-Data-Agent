"""Sensitivity analysis over the multiverse (valid runs only). Pure and deterministic.

For each analytical dimension (covariates, outlier handling, standard errors, model) the valid runs
are grouped by the dimension's level, and we measure how much of the variation in the outcome is
explained by that grouping:

* effect_impact       eta^2 of the effect estimate (between-level variance / total variance)
* significance_impact impurity (Gini) reduction of the significant / not-significant split
* direction_impact    impurity reduction of the effect sign
* conclusion_impact   impurity reduction of the conclusion label (positive / negative / insignificant)
* overall_impact      mean of the four (all in 0-1)

The design is usually unbalanced (runs may be truncated), so impacts are descriptive, not causal.
"""

from collections import Counter
from collections.abc import Callable, Sequence
from statistics import median
from uuid import UUID

import numpy as np

from app.schemas.reliability import (
    Conclusion,
    ConclusionCounts,
    ConclusionFlip,
    DimensionSensitivity,
    LevelStats,
    SensitivityReport,
)
from app.services.run_records import DIMENSIONS, RunRecord, choice_labels, conclusion_of

MIN_IMPACT = 0.01  # below this a dimension is reported as not influential
_METRICS = ("effect", "significance", "direction", "conclusion")


def _gini(labels: Sequence[str]) -> float:
    n = len(labels)
    if n == 0:
        return 0.0
    return 1.0 - sum((c / n) ** 2 for c in Counter(labels).values())


def _impurity_reduction(groups: dict[str, list[str]]) -> float:
    allv = [x for g in groups.values() for x in g]
    total = _gini(allv)
    if total <= 1e-12:
        return 0.0
    within = sum(len(g) / len(allv) * _gini(g) for g in groups.values())
    return max(0.0, (total - within) / total)


def _eta_squared(groups: dict[str, list[float]]) -> float:
    allv = np.array([x for g in groups.values() for x in g], dtype=float)
    ss_total = float(((allv - allv.mean()) ** 2).sum())
    if ss_total <= 1e-18:
        return 0.0
    grand = allv.mean()
    ss_between = sum(len(g) * (float(np.mean(g)) - grand) ** 2 for g in groups.values())
    return min(1.0, max(0.0, ss_between / ss_total))


def _counts(records: Sequence[RunRecord]) -> ConclusionCounts:
    c = Counter(conclusion_of(r.result) for r in records)
    return ConclusionCounts(
        positive=c[Conclusion.POSITIVE], negative=c[Conclusion.NEGATIVE], insignificant=c[Conclusion.INSIGNIFICANT]
    )


def _sign(x: float) -> str:
    return "positive" if x > 0 else "negative" if x < 0 else "zero"


def _dimension(name: str, valid: Sequence[RunRecord]) -> DimensionSensitivity:
    groups: dict[str, list[RunRecord]] = {}
    for r in valid:
        groups.setdefault(choice_labels(r.spec)[name], []).append(r)
    levels = []
    for label in sorted(groups):
        recs = groups[label]
        eff = [r.result.effect_estimate for r in recs]
        levels.append(
            LevelStats(
                level=label,
                runs=len(recs),
                mean_effect=float(np.mean(eff)),
                median_effect=float(median(eff)),
                min_effect=min(eff),
                max_effect=max(eff),
                share_significant=sum(r.result.significant for r in recs) / len(recs),
                conclusions=_counts(recs),
            )
        )
    varied = len(groups) > 1
    if not varied:
        return DimensionSensitivity(
            dimension=name, varied=False, levels=levels, effect_impact=0.0, significance_impact=0.0,
            direction_impact=0.0, conclusion_impact=0.0, overall_impact=0.0, max_level_mean_difference=0.0,
        )  # fmt: skip
    effect = _eta_squared({k: [r.result.effect_estimate for r in v] for k, v in groups.items()})
    sig = _impurity_reduction({k: ["sig" if r.result.significant else "ns" for r in v] for k, v in groups.items()})
    direction = _impurity_reduction({k: [_sign(r.result.effect_estimate) for r in v] for k, v in groups.items()})
    concl = _impurity_reduction({k: [conclusion_of(r.result).value for r in v] for k, v in groups.items()})
    means = [lv.mean_effect for lv in levels]
    return DimensionSensitivity(
        dimension=name,
        varied=True,
        levels=levels,
        effect_impact=round(effect, 4),
        significance_impact=round(sig, 4),
        direction_impact=round(direction, 4),
        conclusion_impact=round(concl, 4),
        overall_impact=round((effect + sig + direction + concl) / 4, 4),
        max_level_mean_difference=max(means) - min(means),
    )


def _top(dims: Sequence[DimensionSensitivity], key: Callable[[DimensionSensitivity], float]) -> str | None:
    best = max(dims, key=key, default=None)  # max() keeps the first of equals -> stable dimension order
    return best.dimension if best is not None and key(best) >= MIN_IMPACT else None


def compute_sensitivity(analysis_id: UUID, records: Sequence[RunRecord]) -> SensitivityReport:
    valid = [r for r in records if r.is_valid]
    notes: list[str] = []
    if len(valid) < 2:
        notes.append("Fewer than two valid runs: sensitivity cannot be assessed.")
    dims = [_dimension(name, valid) for name in DIMENSIONS]
    for d in dims:
        if valid and not d.varied:
            notes.append(f"'{d.dimension}' was not varied across the valid runs.")

    in_order = list(dims)  # DIMENSIONS order, used for stable tie-breaking
    main_by = {
        "effect": _top(in_order, lambda d: d.effect_impact),
        "significance": _top(in_order, lambda d: d.significance_impact),
        "direction": _top(in_order, lambda d: d.direction_impact),
        "conclusion": _top(in_order, lambda d: d.conclusion_impact),
    }
    main = _top(in_order, lambda d: d.overall_impact)
    ranked = sorted(dims, key=lambda d: (-d.overall_impact, DIMENSIONS.index(d.dimension)))

    baseline = next((r for r in valid if r.is_baseline), None)
    flips: list[ConclusionFlip] = []
    base_concl = conclusion_of(baseline.result) if baseline else None
    if baseline is None and valid:
        notes.append("The baseline run is not valid, so conclusion flips are not reported.")
    if baseline is not None:
        base_labels = choice_labels(baseline.spec)
        for r in valid:
            c = conclusion_of(r.result)
            if c != base_concl:
                labels = choice_labels(r.spec)
                flips.append(
                    ConclusionFlip(
                        run_id=r.run_id,
                        run_index=r.run_index,
                        conclusion=c,
                        differs_from_baseline_in=[d for d in DIMENSIONS if labels[d] != base_labels[d]],
                    )
                )
    return SensitivityReport(
        analysis_id=analysis_id,
        valid_runs=len(valid),
        baseline_conclusion=base_concl,
        dimensions=ranked,
        main_sensitivity_factor=main,
        main_factor_by=main_by,
        conclusion_flips=flips,
        notes=notes,
    )
