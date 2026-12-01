"""Deterministic statistical executor.

Pure function of (DataFrame, AnalysisPlan): no I/O, no randomness, no LLM, no dynamic code
or formula strings. Design matrices are built column by column, so column names from the
plan are only ever used as dictionary keys. Phase 3 can call `execute_analysis` repeatedly
with different plans/DataFrames.
"""

import math

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats

from app.core.exceptions import AnalysisExecutionError, PlanValidationError
from app.schemas.analysis import (
    AnalysisPlan,
    AnalysisResult,
    CoefficientRow,
    ConfidenceInterval,
    Direction,
    ModelFit,
    StatisticalMethod,
)
from app.schemas.profile import ColumnType
from app.schemas.specification import (
    HC_COV_TYPE,
    ExecutionOptions,
    OutlierStrategy,
    StandardErrorType,
)
from app.services.analysis_validator import validate_plan
from app.services.profiling import BOOLEAN_TOKENS, TRUE_TOKENS, infer_column_type

MIN_OBSERVATIONS = 5
MAX_CATEGORY_LEVELS = 10
SMALL_SAMPLE = 30

_CORRELATION_MEASURE = {
    StatisticalMethod.PEARSON_CORRELATION: "pearson_r",
    StatisticalMethod.SPEARMAN_CORRELATION: "spearman_rho",
}


def _num(value: float | None) -> float | None:
    """Return a plain finite float, or None for NaN/inf/None."""
    if value is None:
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def _required(value: float | None, name: str) -> float:
    out = _num(value)
    if out is None:
        raise AnalysisExecutionError(
            f"The analysis produced a non-finite {name}; the data may be degenerate.",
            details={"code": "non_finite_result"},
        )
    return out


def _to_binary(series: pd.Series) -> pd.Series:
    def convert(v):
        if v is None or (isinstance(v, float) and math.isnan(v)) or v is pd.NA:
            return np.nan
        if isinstance(v, (bool, np.bool_)):
            return float(v)
        if isinstance(v, str):
            token = v.strip().lower()
            if token in TRUE_TOKENS:
                return 1.0
            if token in BOOLEAN_TOKENS:
                return 0.0
        return np.nan

    return series.map(convert).astype(float)


def _prepare(df: pd.DataFrame, plan: AnalysisPlan, types: dict[str, ColumnType]) -> tuple[pd.DataFrame, int]:
    """Coerce referenced columns and drop incomplete rows (listwise deletion)."""
    names = [plan.target_variable, *plan.predictor_variables, *plan.covariates]
    cols: dict[str, pd.Series] = {}
    for name in names:
        col = df[name]
        kind = types[name]
        if kind is ColumnType.NUMERIC:
            col = pd.to_numeric(col, errors="coerce").astype(float).replace([np.inf, -np.inf], np.nan)
        elif kind is ColumnType.BOOLEAN:
            col = _to_binary(col)
        else:
            col = col.astype("object").map(lambda v: str(v) if pd.notna(v) else np.nan)
        cols[name] = col
    frame = pd.DataFrame(cols).dropna().reset_index(drop=True)
    return frame, len(df) - len(frame)


def _check_enough(n: int, n_terms: int) -> None:
    if n < MIN_OBSERVATIONS or n < n_terms + 2:
        raise AnalysisExecutionError(
            f"Only {n} complete observations are available after dropping missing values; "
            f"at least {max(MIN_OBSERVATIONS, n_terms + 2)} are needed.",
            details={"code": "insufficient_data", "sample_size": n},
        )


def _check_variation(frame: pd.DataFrame, names: list[str], types: dict[str, ColumnType]) -> None:
    for name in names:
        if types[name] is not ColumnType.CATEGORICAL and frame[name].nunique() < 2:
            raise AnalysisExecutionError(
                f"Column '{name}' is constant after removing missing values.",
                details={"code": "zero_variance", "column": name},
            )


def _outlier_columns(plan: AnalysisPlan, types: dict[str, ColumnType], frame: pd.DataFrame) -> list[str]:
    """Numeric, non-binary columns of the model; binary/categorical columns are never trimmed."""
    names = dict.fromkeys([plan.target_variable, *plan.predictor_variables, *plan.covariates])
    return [n for n in names if types[n] is ColumnType.NUMERIC and frame[n].nunique() > 2]


def _apply_outlier_strategy(
    frame: pd.DataFrame, plan: AnalysisPlan, types: dict[str, ColumnType], opts: ExecutionOptions
) -> tuple[pd.DataFrame, int, int, list[str]]:
    """Return (frame, rows_removed, values_modified, notes). Pure and deterministic."""
    strategy = opts.outlier_strategy
    if strategy is OutlierStrategy.NONE:
        return frame, 0, 0, []
    cols = _outlier_columns(plan, types, frame)
    notes: list[str] = []

    if strategy is OutlierStrategy.WINSORIZE:
        out, modified = frame.copy(), 0
        for c in cols:
            lo, hi = frame[c].quantile(opts.winsor_lower), frame[c].quantile(opts.winsor_upper)
            out[c] = frame[c].clip(lower=lo, upper=hi)
            modified += int((out[c] != frame[c]).sum())
        return out, 0, modified, ([f"{modified} value(s) winsorized."] if modified else [])

    keep = pd.Series(True, index=frame.index)
    for c in cols:
        if strategy is OutlierStrategy.IQR_FILTER:
            q1, q3 = frame[c].quantile(0.25), frame[c].quantile(0.75)
            iqr = q3 - q1
            if iqr == 0:
                notes.append(f"IQR is 0 for '{c}'; outlier filter skipped for this column.")
                continue
            keep &= frame[c].between(q1 - opts.iqr_multiplier * iqr, q3 + opts.iqr_multiplier * iqr)
        else:  # ZSCORE_FILTER
            std = frame[c].std(ddof=1)
            if not std or not math.isfinite(std):
                continue
            keep &= ((frame[c] - frame[c].mean()) / std).abs() <= opts.zscore_threshold
    removed = int((~keep).sum())
    if removed:
        notes.append(f"{removed} row(s) removed as outliers ({strategy.value}).")
    return frame[keep].reset_index(drop=True), removed, 0, notes


def _direction(estimate: float) -> Direction:
    if estimate > 0:
        return Direction.POSITIVE
    if estimate < 0:
        return Direction.NEGATIVE
    return Direction.NONE


def _warnings(n: int, dropped: int) -> list[str]:
    out = []
    if dropped:
        out.append(f"{dropped} row(s) with missing or non-numeric values were dropped.")
    if n < SMALL_SAMPLE:
        out.append(f"Small sample (n={n}); p-values and intervals may be unreliable.")
    return out


def _fisher_ci(r: float, se: float, alpha: float) -> tuple[float, float]:
    z = math.atanh(min(max(r, -1 + 1e-12), 1 - 1e-12))
    crit = stats.norm.ppf(1 - alpha / 2)
    return math.tanh(z - crit * se), math.tanh(z + crit * se)


def _run_correlation(frame: pd.DataFrame, plan: AnalysisPlan, dropped: int) -> AnalysisResult:
    x, y = frame[plan.predictor_variables[0]], frame[plan.target_variable]
    n = len(frame)
    if plan.method is StatisticalMethod.PEARSON_CORRELATION:
        r, p = stats.pearsonr(x, y)
        se_z = 1 / math.sqrt(n - 3)
    else:
        r, p = stats.spearmanr(x, y)
        se_z = math.sqrt((1 + float(r) ** 2 / 2) / (n - 3))  # Bonett & Wright (2000)
    r, p = _required(r, "correlation"), _required(p, "p-value")
    lower, upper = _fisher_ci(r, se_z, plan.alpha)
    t_stat = _num(r * math.sqrt((n - 2) / (1 - r * r))) if abs(r) < 1 else None
    return AnalysisResult(
        method=plan.method,
        analysis_type=plan.analysis_type,
        target_variable=plan.target_variable,
        predictor_variables=plan.predictor_variables,
        covariates=plan.covariates,
        primary_predictor=plan.predictor_variables[0],
        effect_measure=_CORRELATION_MEASURE[plan.method],
        effect_estimate=r,
        standard_error=None,
        test_statistic=t_stat,
        p_value=p,
        confidence_interval=ConfidenceInterval(lower=lower, upper=upper, level=1 - plan.alpha),
        alpha=plan.alpha,
        significant=p < plan.alpha,
        direction=_direction(r),
        sample_size=n,
        rows_dropped_missing=dropped,
        warnings=_warnings(n, dropped),
    )


def _design_matrix(frame: pd.DataFrame, plan: AnalysisPlan, types: dict[str, ColumnType]) -> pd.DataFrame:
    parts: list[pd.DataFrame] = []
    for name in [*plan.predictor_variables, *plan.covariates]:
        if types[name] is ColumnType.CATEGORICAL:
            levels = frame[name].nunique()
            if levels < 2 or levels > MAX_CATEGORY_LEVELS:
                raise AnalysisExecutionError(
                    f"Categorical covariate '{name}' has {levels} level(s); between 2 and "
                    f"{MAX_CATEGORY_LEVELS} are supported.",
                    details={"code": "unsupported_categorical", "column": name},
                )
            parts.append(pd.get_dummies(frame[name], prefix=name, prefix_sep="=", drop_first=True, dtype=float))
        else:
            parts.append(frame[[name]])
    return pd.concat(parts, axis=1)


def _run_regression(
    frame: pd.DataFrame,
    plan: AnalysisPlan,
    types: dict[str, ColumnType],
    dropped: int,
    standard_error: StandardErrorType = StandardErrorType.CLASSICAL,
) -> AnalysisResult:
    X = _design_matrix(frame, plan, types)
    n = len(frame)
    _check_enough(n, X.shape[1])
    X = sm.add_constant(X, has_constant="add")
    if np.linalg.matrix_rank(X.to_numpy()) < X.shape[1]:
        raise AnalysisExecutionError(
            "Predictors are perfectly collinear; the regression cannot be estimated.",
            details={"code": "perfect_collinearity"},
        )
    # Robust covariances keep t-based inference so classical and HC results stay comparable.
    model = sm.OLS(frame[plan.target_variable].to_numpy(), X).fit(
        cov_type=HC_COV_TYPE[standard_error], use_t=True
    )

    conf = np.asarray(model.conf_int(alpha=plan.alpha))
    params, bse, tvalues, pvalues = (np.asarray(a) for a in (model.params, model.bse, model.tvalues, model.pvalues))
    terms = list(X.columns)
    rows = [
        CoefficientRow(
            term=term,
            estimate=_required(params[i], f"estimate for {term}"),
            std_error=_required(bse[i], f"standard error for {term}"),
            statistic=_num(tvalues[i]),
            p_value=_required(pvalues[i], f"p-value for {term}"),
            ci_lower=_required(conf[i, 0], f"interval for {term}"),
            ci_upper=_required(conf[i, 1], f"interval for {term}"),
        )
        for i, term in enumerate(terms)
    ]
    primary = plan.predictor_variables[0]
    row = rows[terms.index(primary)]
    return AnalysisResult(
        method=plan.method,
        analysis_type=plan.analysis_type,
        target_variable=plan.target_variable,
        predictor_variables=plan.predictor_variables,
        covariates=plan.covariates,
        primary_predictor=primary,
        effect_measure="regression_coefficient",
        effect_estimate=row.estimate,
        standard_error=row.std_error,
        test_statistic=row.statistic,
        p_value=row.p_value,
        confidence_interval=ConfidenceInterval(lower=row.ci_lower, upper=row.ci_upper, level=1 - plan.alpha),
        alpha=plan.alpha,
        significant=row.p_value < plan.alpha,
        direction=_direction(row.estimate),
        sample_size=n,
        rows_dropped_missing=dropped,
        model_fit=ModelFit(
            r_squared=_required(model.rsquared, "R-squared"),
            adj_r_squared=_required(model.rsquared_adj, "adjusted R-squared"),
            f_statistic=_num(model.fvalue),
            f_p_value=_num(model.f_pvalue),
        ),
        coefficients=rows,
        warnings=_warnings(n, dropped),
    )


def execute_analysis(
    df: pd.DataFrame, plan: AnalysisPlan, options: ExecutionOptions | None = None
) -> AnalysisResult:
    """Run the plan on `df`. Raises PlanValidationError or AnalysisExecutionError; never returns NaN.

    `options` selects the outlier strategy and standard-error type (multiverse variations);
    the defaults reproduce the plain Phase 2 analysis.
    """
    opts = options or ExecutionOptions()
    referenced = [plan.target_variable, *plan.predictor_variables, *plan.covariates]
    types = {name: infer_column_type(df[name]) for name in dict.fromkeys(referenced) if name in df.columns}
    validate_plan(plan, types)
    is_correlation = plan.analysis_type.value == "correlation"
    if is_correlation and opts.standard_error is not StandardErrorType.CLASSICAL:
        raise PlanValidationError(
            "Robust standard errors do not apply to correlation methods.",
            details=[{"field": "standard_error", "code": "se_not_applicable", "message": opts.standard_error.value}],
        )

    n_terms = len(plan.predictor_variables) + len(plan.covariates)
    frame, dropped = _prepare(df, plan, types)
    _check_enough(len(frame), n_terms)
    frame, removed, modified, notes = _apply_outlier_strategy(frame, plan, types, opts)
    _check_enough(len(frame), n_terms)
    _check_variation(frame, [plan.target_variable, *plan.predictor_variables], types)

    if is_correlation:
        result = _run_correlation(frame, plan, dropped)
    else:
        result = _run_regression(frame, plan, types, dropped, opts.standard_error)
    return result.model_copy(
        update={
            "rows_dropped_outliers": removed,
            "values_modified_outliers": modified,
            "outlier_strategy": opts.outlier_strategy.value,
            "standard_error_type": opts.standard_error.value,
            "warnings": [*result.warnings, *notes],
        }
    )
