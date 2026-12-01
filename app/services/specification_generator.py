"""Deterministic generation of the multiverse of analysis specifications.

The LLM only produced the base AnalysisPlan. The variations below are defined by the backend:

* covariate sets  - every subset (up to a size cap) of the plan's covariates plus any explicitly
                    requested candidate covariates
* outlier handling - none / IQR filter / winsorization (/ z-score filter, opt-in)
* standard errors  - classical / HC0-HC3 (regression only)
* correlation type - Pearson and Spearman (correlation plans only)

Every candidate is validated, de-duplicated by canonical hash, ordered deterministically and
trimmed to `max_runs`.
"""

from dataclasses import dataclass
from itertools import combinations, product

from app.core.exceptions import InsufficientSpecificationsError, MultiverseConfigError
from app.schemas.analysis import AnalysisPlan, StatisticalMethod
from app.schemas.multiverse import GenerationReport, MultiverseConfig
from app.schemas.profile import ColumnType
from app.schemas.specification import (
    AnalysisSpecification,
    OutlierStrategy,
    SpecificationConfig,
    StandardErrorType,
)
from app.services.analysis_validator import COVARIATE_TYPES
from app.services.specification_validator import collect_specification_issues

CORRELATION_METHODS = (StatisticalMethod.PEARSON_CORRELATION, StatisticalMethod.SPEARMAN_CORRELATION)


@dataclass(frozen=True)
class GenerationResult:
    specifications: list[AnalysisSpecification]
    report: GenerationReport


def resolve_run_limits(
    config: MultiverseConfig, default_max: int, default_min: int, hard_max: int
) -> tuple[int, int]:
    max_runs = config.max_runs if config.max_runs is not None else default_max
    min_runs = config.min_runs if config.min_runs is not None else default_min
    if max_runs > hard_max:
        raise MultiverseConfigError(f"max_runs may not exceed {hard_max}.")
    if min_runs > max_runs:
        raise MultiverseConfigError(f"min_runs ({min_runs}) cannot exceed max_runs ({max_runs}).")
    return max_runs, min_runs


def _covariate_pool(plan: AnalysisPlan, config: MultiverseConfig, types: dict[str, ColumnType]) -> list[str]:
    pool = list(dict.fromkeys([*plan.covariates, *config.candidate_covariates]))
    roles = {plan.target_variable, *plan.predictor_variables}
    problems = []
    for name in pool:
        if name not in types:
            problems.append({"field": "candidate_covariates", "code": "unknown_column", "message": f"Column '{name}' does not exist in the dataset."})
        elif name in roles:
            problems.append({"field": "candidate_covariates", "code": "role_conflict", "message": f"'{name}' is already the target or a predictor."})
        elif types[name] not in COVARIATE_TYPES:
            problems.append({"field": "candidate_covariates", "code": "type_mismatch", "message": f"'{name}' is {types[name].value} and cannot be a covariate."})
    if problems:
        raise MultiverseConfigError("Invalid covariate candidates.", details=problems)
    return pool


def _covariate_sets(plan: AnalysisPlan, pool: list[str], max_size: int) -> list[tuple[str, ...]]:
    sets: list[tuple[str, ...]] = [
        combo for size in range(0, min(len(pool), max_size) + 1) for combo in combinations(pool, size)
    ]
    baseline = tuple(plan.covariates)
    if baseline not in sets:  # the plan's own covariate set is always part of the multiverse
        sets.append(baseline)
    return sets


def _regression_model(n_covariates: int, n_fixed: int) -> StatisticalMethod:
    if n_covariates + n_fixed == 0:
        return StatisticalMethod.SIMPLE_LINEAR_REGRESSION
    return StatisticalMethod.MULTIPLE_LINEAR_REGRESSION


def generate_specifications(
    plan: AnalysisPlan,
    column_types: dict[str, ColumnType],
    config: MultiverseConfig,
    *,
    max_runs: int,
    min_runs: int,
) -> GenerationResult:
    is_correlation = plan.analysis_type.value == "correlation"
    notes: list[str] = []
    fixed = list(plan.predictor_variables[1:])
    spec_config = SpecificationConfig(alpha=plan.alpha, fixed_covariates=fixed)

    pool = _covariate_pool(plan, config, column_types)
    if is_correlation:
        if pool:
            notes.append("Covariates are not supported by correlation methods and were ignored.")
        pool = []
        variants = [
            (m, (), o, StandardErrorType.CLASSICAL)
            for m, o in product(CORRELATION_METHODS, config.outlier_strategies)
        ]
        if set(config.standard_errors) != {StandardErrorType.CLASSICAL}:
            notes.append("Standard-error variations do not apply to correlation methods.")
    else:
        variants = [
            (_regression_model(len(cs), len(fixed)), cs, o, se)
            for cs, o, se in product(
                _covariate_sets(plan, pool, config.max_covariate_set_size),
                config.outlier_strategies,
                config.standard_errors,
            )
        ]

    base_covs = set(plan.covariates)
    candidates: list[tuple[int, int, AnalysisSpecification]] = []
    seen: set[str] = set()
    skipped_invalid = 0
    for order, (model, covs, outlier, se) in enumerate(variants):
        spec = AnalysisSpecification(
            model=model,
            target=plan.target_variable,
            predictor=plan.predictor_variables[0],
            covariates=list(covs),
            outlier_strategy=outlier,
            standard_error=se,
            config=spec_config,
        )
        if collect_specification_issues(spec, plan, column_types, pool):
            skipped_invalid += 1  # never emit an invalid specification
            continue
        if spec.spec_hash in seen:
            continue
        seen.add(spec.spec_hash)
        distance = (
            len(set(covs) ^ base_covs)
            + (outlier is not OutlierStrategy.NONE)
            + (se is not StandardErrorType.CLASSICAL)
            + (model is not plan.method and is_correlation)
        )
        candidates.append((distance, order, spec))

    # Closest to the plan's own choices first (baseline = run 0); ties keep grid order.
    candidates.sort(key=lambda c: (c[0], c[1]))
    selected = [spec for _, _, spec in candidates[:max_runs]]

    if len(selected) < min_runs:
        raise InsufficientSpecificationsError(
            f"Only {len(selected)} valid specification(s) can be generated; at least {min_runs} required.",
            details={"generated": len(selected), "min_runs": min_runs, "candidates": len(candidates)},
        )
    report = GenerationReport(
        candidates=len(candidates),
        selected=len(selected),
        truncated=len(candidates) > len(selected),
        max_runs=max_runs,
        min_runs=min_runs,
        covariate_pool=pool,
        skipped_invalid=skipped_invalid,
        notes=notes,
    )
    return GenerationResult(selected, report)


def baseline_hash(plan: AnalysisPlan) -> str:
    """Hash of the specification equal to the plan's own choices (no outlier handling, classical SE)."""
    fixed = list(plan.predictor_variables[1:])
    return AnalysisSpecification(
        model=plan.method,
        target=plan.target_variable,
        predictor=plan.predictor_variables[0],
        covariates=list(plan.covariates),
        config=SpecificationConfig(alpha=plan.alpha, fixed_covariates=fixed),
    ).spec_hash
