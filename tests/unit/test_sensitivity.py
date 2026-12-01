from uuid import uuid4

from app.schemas.audit import AuditVerdict
from app.schemas.reliability import Conclusion
from app.services.sensitivity import compute_sensitivity
from app.services.specification_curve import build_specification_curve
from tests.helpers import make_record

AID = uuid4()


def _grid(effect_fn, p_fn=lambda **k: 0.001):
    """Full grid of covariates x outlier x SE with effects/p-values from callables."""
    recs, i = [], 0
    for cov in ([], ["age"], ["income"], ["age", "income"]):
        for out in ("none", "iqr_filter", "winsorize"):
            for se in ("classical", "HC3"):
                kw = dict(cov=tuple(cov), out=out, se=se)
                recs.append(
                    make_record(i, effect=effect_fn(**kw), p=p_fn(**kw), covariates=cov, outlier=out, se=se, baseline=(i == 0))
                )
                i += 1
    return recs


def _dim(report, name):
    return next(d for d in report.dimensions if d.dimension == name)


def test_outlier_strategy_drives_effect_and_conclusion():
    recs = _grid(
        effect_fn=lambda cov, out, se: 1.0 if out == "none" else 3.0,
        p_fn=lambda cov, out, se: 0.4 if out == "none" else 0.001,
    )
    rep = compute_sensitivity(AID, recs)
    assert rep.main_sensitivity_factor == "outlier_strategy"
    assert rep.dimensions[0].dimension == "outlier_strategy"
    out = _dim(rep, "outlier_strategy")
    assert out.effect_impact > 0.9 and out.conclusion_impact > 0.5 and out.significance_impact > 0.5
    assert _dim(rep, "covariates").overall_impact == 0.0
    assert _dim(rep, "standard_error").overall_impact == 0.0
    assert rep.main_factor_by["effect"] == "outlier_strategy"


def test_covariate_choice_drives_direction_flip():
    recs = _grid(effect_fn=lambda cov, out, se: -2.0 if "age" in cov else 2.0)
    rep = compute_sensitivity(AID, recs)
    assert rep.main_sensitivity_factor == "covariates"
    cov = _dim(rep, "covariates")
    assert cov.direction_impact > 0.4 and cov.conclusion_impact > 0.4
    assert rep.main_factor_by["direction"] == "covariates"
    assert rep.baseline_conclusion is Conclusion.POSITIVE
    assert rep.conclusion_flips and all(f.conclusion is Conclusion.NEGATIVE for f in rep.conclusion_flips)
    assert all("covariates" in f.differs_from_baseline_in for f in rep.conclusion_flips)


def test_standard_error_only_changes_significance():
    recs = _grid(effect_fn=lambda cov, out, se: 2.0, p_fn=lambda cov, out, se: 0.001 if se == "classical" else 0.2)
    rep = compute_sensitivity(AID, recs)
    se = _dim(rep, "standard_error")
    assert se.effect_impact == 0.0 and se.significance_impact == 1.0 and se.direction_impact == 0.0
    assert rep.main_factor_by["significance"] == "standard_error"
    assert rep.main_factor_by["effect"] is None


def test_no_dimension_matters_when_results_identical():
    rep = compute_sensitivity(AID, _grid(effect_fn=lambda cov, out, se: 2.0))
    assert rep.main_sensitivity_factor is None and not rep.conclusion_flips
    assert all(d.overall_impact == 0.0 for d in rep.dimensions)
    assert all(v is None for v in rep.main_factor_by.values())


def test_level_statistics():
    rep = compute_sensitivity(AID, _grid(effect_fn=lambda cov, out, se: 1.0 if out == "none" else 3.0))
    levels = {lv.level: lv for lv in _dim(rep, "outlier_strategy").levels}
    assert levels["none"].mean_effect == 1.0 and levels["none"].runs == 8
    assert levels["iqr_filter"].max_effect == 3.0
    assert _dim(rep, "outlier_strategy").max_level_mean_difference == 2.0
    assert {lv.level for lv in _dim(rep, "covariates").levels} == {"none", "age", "income", "age+income"}


def test_invalid_runs_are_ignored():
    recs = _grid(effect_fn=lambda cov, out, se: 2.0)
    recs.append(make_record(99, effect=-50.0, p=0.0, verdict=AuditVerdict.FAIL, outlier="winsorize", se="HC3"))
    rep = compute_sensitivity(AID, recs)
    assert rep.valid_runs == 24 and rep.main_sensitivity_factor is None


def test_unvaried_dimension_noted_and_empty_case():
    rep = compute_sensitivity(AID, [make_record(0, baseline=True), make_record(1, outlier="iqr_filter")])
    assert _dim(rep, "model").varied is False and any("not varied" in n for n in rep.notes)
    empty = compute_sensitivity(AID, [])
    assert empty.valid_runs == 0 and empty.main_sensitivity_factor is None and empty.notes


def test_baseline_invalid_means_no_flips():
    recs = [make_record(0, verdict=AuditVerdict.FAIL, baseline=True), make_record(1, effect=2.0), make_record(2, effect=-2.0)]
    rep = compute_sensitivity(AID, recs)
    assert rep.baseline_conclusion is None and rep.conclusion_flips == []


def test_specification_curve_structure():
    recs = _grid(effect_fn=lambda cov, out, se: {"none": 1.0, "iqr_filter": 2.0, "winsorize": 3.0}[out] + 0.01 * len(cov))
    recs.append(make_record(30, verdict=AuditVerdict.FAIL, result=None, outlier="winsorize", se="HC3"))
    curve = build_specification_curve(AID, recs)
    effects = [p.effect for p in curve.points]
    assert effects == sorted(effects) and [p.rank for p in curve.points] == list(range(1, 25))
    assert curve.summary.valid_runs == 24 and curve.summary.excluded_runs == 1
    assert curve.summary.effect_min == effects[0] and curve.summary.effect_max == effects[-1]
    assert curve.summary.share_significant == 1.0
    assert [e.run_index for e in curve.excluded] == [30] and curve.excluded[0].reasons
    dims = {d.dimension: d.levels for d in curve.dimensions}
    assert dims["outlier_strategy"] == ["iqr_filter", "none", "winsorize"] and dims["standard_error"] == ["HC3", "classical"]
    p = curve.points[0]
    assert p.choices.outlier_strategy and p.ci_lower < p.effect < p.ci_upper and p.audit_verdict == "PASS"


def test_specification_curve_empty():
    curve = build_specification_curve(AID, [])
    assert curve.points == [] and curve.summary.effect_median is None and curve.effect_measure is None
