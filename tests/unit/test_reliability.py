from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.analysis import RunStatus
from app.schemas.audit import AuditVerdict
from app.schemas.reliability import Conclusion, ReliabilityClass, ReliabilityConfig
from app.services.reliability import classify, compute_reliability
from app.services.sensitivity import compute_sensitivity
from tests.helpers import make_record, make_result, make_spec

AID = uuid4()


def _report(records, quality=90.0, config=None):
    return compute_reliability(AID, records, quality, config, compute_sensitivity(AID, records))


def _stable(n=20, **kw):
    return [make_record(i, effect=2.0 + 0.01 * (i % 3), baseline=(i == 0), **kw) for i in range(n)]


def test_stable_positive_result_scores_high():
    r = _report(_stable())
    assert r.total_runs == r.valid_runs == 20 and r.invalid_runs == 0
    assert r.conclusions.positive == 20 and r.dominant_conclusion is Conclusion.POSITIVE
    assert r.conclusion_stability == 100.0 and r.significance_stability == 100.0
    assert r.audit.pass_rate == 100.0
    assert r.effect.minimum <= r.effect.median <= r.effect.maximum
    assert r.effect.dispersion_in_standard_errors < 0.05
    assert r.reliability_score > 95 and r.classification is ReliabilityClass.VERY_HIGH
    assert abs(sum(c.points for c in r.components) - r.reliability_score) < 0.05
    assert "not scientifically validated" in r.disclaimer


def test_spec_example_23_positive_3_insignificant_1_negative():
    recs = (
        [make_record(i, effect=2.0, p=0.001) for i in range(23)]
        + [make_record(23 + i, effect=0.2, p=0.4) for i in range(3)]
        + [make_record(26, effect=-2.0, p=0.001)]
    )
    r = _report(recs)
    assert (r.conclusions.positive, r.conclusions.insignificant, r.conclusions.negative) == (23, 3, 1)
    assert r.dominant_conclusion is Conclusion.POSITIVE
    assert r.conclusion_stability == pytest.approx(23 / 27 * 100, abs=0.01)
    assert r.significance_stability == pytest.approx(24 / 27 * 100, abs=0.01)


def test_rejected_and_failed_runs_are_excluded_from_stability():
    recs = _stable(10)
    recs += [make_record(10 + i, effect=-5.0, p=0.0001, verdict=AuditVerdict.FAIL) for i in range(5)]  # rejected
    recs += [make_record(15, verdict=AuditVerdict.FAIL, result=None, status=RunStatus.FAILED)]  # exec failure
    r = _report(recs)
    assert r.total_runs == 16 and r.valid_runs == 10 and r.invalid_runs == 6
    assert r.rejected_runs == 5 and r.failed_runs == 1
    assert r.conclusions.negative == 0 and r.conclusion_stability == 100.0
    assert r.audit.failed == 6 and r.audit.pass_rate == pytest.approx(10 / 16 * 100, abs=0.01)


def test_warning_runs_count_as_valid():
    recs = _stable(4) + [make_record(4, verdict=AuditVerdict.PASS_WITH_WARNING)]
    r = _report(recs)
    assert r.valid_runs == 5 and r.audit.passed_with_warning == 1 and r.audit.pass_rate == 100.0


def test_unstable_result_scores_low():
    recs = []
    for i in range(12):
        recs.append(make_record(i, effect=3.0, p=0.001))  # positive
    for i in range(12, 24):
        recs.append(make_record(i, effect=-3.0, p=0.001))  # negative
    for i in range(24, 30):
        recs.append(make_record(i, effect=0.1, p=0.6))  # insignificant
    r = _report(recs)
    assert r.conclusion_stability == 40.0
    assert r.effect.dispersion_in_standard_errors > 2  # estimates wander over many SEs
    assert r.components[2].value == 0.0  # effect stability floor
    assert r.reliability_score < 60 and r.classification in (ReliabilityClass.LOW, ReliabilityClass.VERY_LOW)


def test_mixed_conclusions_tie_prefers_least_committal():
    recs = [make_record(i, effect=2.0, p=0.001) for i in range(5)] + [
        make_record(5 + i, effect=0.1, p=0.7) for i in range(5)
    ]
    r = _report(recs)
    assert r.dominant_conclusion is Conclusion.INSIGNIFICANT and r.dominant_conclusion_tie
    assert r.conclusion_stability == 50.0 and any("tied" in w for w in r.warnings)


def test_all_runs_invalid():
    recs = [make_record(i, verdict=AuditVerdict.FAIL, result=None, status=RunStatus.FAILED) for i in range(6)]
    r = _report(recs, quality=95)
    assert r.valid_runs == 0 and r.invalid_runs == 6
    assert r.conclusion_stability is None and r.significance_stability is None and r.effect is None
    assert r.dominant_conclusion is None
    assert r.reliability_score == 0.0 and r.classification is ReliabilityClass.VERY_LOW
    assert all(c.value == 0 for c in r.components)
    assert any("No valid runs" in w for w in r.warnings)


def test_single_valid_run_warns():
    r = _report([make_record(0, baseline=True)])
    assert r.valid_runs == 1 and r.effect.std == 0.0 and any("weak" in w for w in r.warnings)


def test_unaudited_runs_count_as_invalid():
    recs = _stable(5) + [make_record(5, verdict=None, status=RunStatus.COMPLETED)]
    recs[-1] = recs[-1].__class__(**{**recs[-1].__dict__, "verdict": None})
    r = _report(recs)
    assert r.valid_runs == 5 and any("not been audited" in w for w in r.warnings)


def test_data_quality_component_and_weights_are_configurable():
    recs = _stable(10)
    low = _report(recs, quality=40)
    high = _report(recs, quality=100)
    assert high.reliability_score - low.reliability_score == pytest.approx(0.15 * 60, abs=0.05)
    only_quality = ReliabilityConfig(
        conclusion_agreement=0, significance_stability=0, effect_stability=0, audit_pass_rate=0, data_quality=1
    )
    assert _report(recs, quality=42, config=only_quality).reliability_score == 42.0


def test_weights_must_sum_to_one():
    with pytest.raises(ValidationError):
        ReliabilityConfig(conclusion_agreement=0.5)
    assert ReliabilityConfig().conclusion_agreement == 0.30


@pytest.mark.parametrize(
    "score,expected",
    [
        (100, "VERY_HIGH"), (90, "VERY_HIGH"), (89.99, "HIGH"), (75, "HIGH"), (74.99, "MODERATE"),
        (60, "MODERATE"), (59.99, "LOW"), (40, "LOW"), (39.99, "VERY_LOW"), (0, "VERY_LOW"),
    ],
)  # fmt: skip
def test_classification_boundaries(score, expected):
    assert classify(score).value == expected


def test_main_sensitivity_factor_is_reported():
    recs = [
        make_record(i, effect=(3.0 if o == "iqr_filter" else 0.1), p=(0.001 if o == "iqr_filter" else 0.6), outlier=o)
        for i, o in enumerate(["none", "iqr_filter"] * 5)
    ]
    assert _report(recs).main_sensitivity_factor == "outlier_strategy"


def test_deterministic():
    recs = _stable(8)
    assert _report(recs).model_dump() == _report(recs).model_dump()


def test_effect_stability_with_zero_se_falls_back_to_the_effect_size():
    same = [make_record(i, effect=1.0, stderr=0.0) for i in range(4)]
    assert _report(same).components[2].value == 100.0
    # No standard error to judge against: spread is relative to |median| (std 1.29 / 1.5 -> 1 - 0.86/2).
    differ = [make_record(i, effect=float(i), stderr=0.0) for i in range(4)]
    assert _report(differ).components[2].value == 56.97
    # Every estimate zero and no standard error: nothing to scale by, so only identical estimates are stable.
    zeros = [make_record(i, effect=0.0, stderr=0.0) for i in range(4)]
    assert _report(zeros).components[2].value == 100.0


def test_effect_stability_is_relative_to_a_clear_effect_but_strict_near_zero():
    # Clear effect (~10 SE away from zero) whose size moves by ~5 %: stable, although the spread is many SEs.
    clear = [make_record(i, effect=10.0 + 0.5 * (i % 5), stderr=0.1) for i in range(10)]
    r = _report(clear)
    assert r.effect.dispersion_in_standard_errors > 5  # the old measure would have scored this 0
    assert r.components[2].value > 90
    # Effect near zero: the same absolute spread is many SEs and many times the effect, so it is penalised.
    noisy = [make_record(i, effect=-0.8 + 0.4 * (i % 5), p=0.5, stderr=0.1) for i in range(10)]
    assert _report(noisy).components[2].value == 0.0


def test_insignificant_majority_warns_that_it_is_not_evidence_of_no_effect():
    recs = [make_record(i, effect=0.1, p=0.6, baseline=(i == 0)) for i in range(10)]
    r = _report(recs)
    assert r.dominant_conclusion is Conclusion.INSIGNIFICANT
    assert any("absence of evidence" in w for w in r.warnings)
    assert not any("absence of evidence" in w for w in _report(_stable()).warnings)  # a clear positive result is not caveated


def test_small_samples_are_flagged():
    small = [make_record(i, effect=2.0, baseline=(i == 0), result=make_result(2.0, 0.001, 0.5, n=30)) for i in range(10)]
    assert any("Small sample (median n=30" in w for w in _report(small).warnings)
    large = [make_record(i, effect=2.0, baseline=(i == 0), result=make_result(2.0, 0.001, 0.5, n=500)) for i in range(10)]
    assert not any("Small sample" in w for w in _report(large).warnings)
