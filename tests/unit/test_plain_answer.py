from app.schemas.analysis import AnalysisResult, CoefficientRow, ModelFit
from app.schemas.audit import AuditVerdict
from app.services.plain_answer import build_plain_answer
from tests.helpers import make_record, make_result
from tests.unit.test_report_builder import AID, _build, _stable


def _answer(records, result=None):
    r = _build(records)
    return build_plain_answer(result=result or r.primary_result, report=r.reliability, supporting_runs=r.supporting_runs.count, sensitivity=r.sensitivity)


def test_stable_positive_effect_is_explained_in_everyday_words():
    text = " ".join(_answer(_stable()))
    assert text.startswith("Yes.") and "higher" in text
    assert "all 10 versions" in text and "very confident" in text
    assert "cannot prove" in text  # association is never presented as cause
    assert "specification" not in text and "p-value" not in text  # no jargon


def test_insignificant_result_says_no_clear_evidence():
    recs = [make_record(i, effect=0.1, p=0.8) for i in range(10)]
    text = " ".join(_answer(recs, make_result(effect=0.1, p=0.8)))
    assert "no clear evidence" in text.lower()


def test_other_significant_factors_are_named_as_drivers():
    base = make_result()
    coefs = [
        CoefficientRow(term="const", estimate=1, std_error=1, statistic=1, p_value=0.001, ci_lower=0, ci_upper=2),
        CoefficientRow(term=base.primary_predictor, estimate=2, std_error=0.1, statistic=20, p_value=0.0001, ci_lower=1.8, ci_upper=2.2),
        CoefficientRow(term="store_size", estimate=-0.5, std_error=0.1, statistic=-5, p_value=0.001, ci_lower=-0.7, ci_upper=-0.3),
        CoefficientRow(term="noise", estimate=0.1, std_error=0.5, statistic=0.2, p_value=0.8, ci_lower=-0.9, ci_upper=1.1),
    ]
    result = base.model_copy(update={"coefficients": coefs, "model_fit": ModelFit(r_squared=0.6, adj_r_squared=0.58, f_statistic=10, f_p_value=0.001)})
    text = " ".join(_answer(_stable(), result))
    assert "store size" in text and "noise" not in text and "const" not in text
    assert "58%" in text


def test_no_valid_runs_explains_what_to_do_next():
    recs = [make_record(i, verdict=AuditVerdict.FAIL, result=None) for i in range(4)]
    text = " ".join(_build(recs).headline.plain_answer)
    assert "could not give you a trustworthy answer" in text and "Data readiness" in text
