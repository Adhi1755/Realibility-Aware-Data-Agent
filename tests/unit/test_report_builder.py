from types import SimpleNamespace
from uuid import uuid4

from app.schemas.analysis import AnalysisPlan, RunStatus
from app.schemas.audit import AuditVerdict
from app.schemas.report import DatasetSummary, FinalReport
from app.services.reliability import compute_reliability
from app.services.report_builder import build_final_report, headline_summary, summarize_audits, supporting_runs
from app.services.sensitivity import compute_sensitivity
from app.services.specification_curve import build_specification_curve
from tests.fakes import plan_dict
from tests.helpers import make_record, make_result

AID = uuid4()
PLAN = AnalysisPlan.model_validate(plan_dict())


def _build(records, quality=90.0, audits=()):
    rel = compute_reliability(AID, records, quality, None, compute_sensitivity(AID, records))
    return build_final_report(
        analysis_id=AID, job_id=uuid4(), question="Does advertising affect sales?",
        dataset=DatasetSummary(id=uuid4(), original_filename="d.csv", file_type="csv", row_count=100, column_count=4, quality_score=quality),
        plan=PLAN, primary_result=make_result(), records=records, reliability=rel,
        sensitivity=compute_sensitivity(AID, records), curve=build_specification_curve(AID, records),
        audits=list(audits), reproducibility={"seed": 1},
    )  # fmt: skip


def _stable(n=10):
    return [make_record(i, effect=2.0 + 0.01 * i, baseline=(i == 0)) for i in range(n)]


def _audit(verdict="PASS", llm="completed", repro="verified", reasons=(), warnings=()):
    return SimpleNamespace(verdict=AuditVerdict(verdict), llm_status=llm, reproducibility={"status": repro},
                           failure_reasons=list(reasons), warnings=list(warnings))  # fmt: skip


def test_report_contains_every_frontend_field():
    r = _build(_stable())
    h = r.headline
    assert h.reliability_score == r.reliability.reliability_score and h.reliability_level == r.reliability.classification.value
    assert h.total_runs == h.valid_runs == h.supporting_runs == 10
    assert h.conclusion_stability == 100.0 and h.effect_min < h.effect_median < h.effect_max
    assert r.primary_result is not None and r.question and r.plan.target_variable == "sales"
    assert len(r.specification_curve.points) == 10 and r.sensitivity.valid_runs == 10
    assert r.supporting_runs.count == 10 and len(r.supporting_runs.run_ids) == 10 and r.supporting_runs.share == 100.0
    assert "prototype" in r.disclaimer


def test_report_round_trips_through_json():
    r = _build(_stable())
    again = FinalReport.model_validate(r.model_dump(mode="json"))
    assert again.model_dump(mode="json") == r.model_dump(mode="json")


def test_supporting_runs_only_counts_valid_runs_with_the_dominant_conclusion():
    recs = _stable(6) + [make_record(6, effect=-2.0, p=0.001)] + [make_record(7, effect=2.0, verdict=AuditVerdict.FAIL)]
    rel = compute_reliability(AID, recs, 90, None, None)
    sup = supporting_runs(recs, rel)
    assert sup.count == 6 and sup.share == round(100 * 6 / 7, 2) and sup.conclusion.value == "positive"


def test_headline_text_cases():
    stable = _build(_stable()).headline.summary
    assert "10 of 10 valid specifications (100%) support the conclusion: positive." in stable
    assert "ranges from" in stable and "Reliability: very high" in stable and "prototype" in stable

    recs = _stable(5) + [make_record(5 + i, verdict=AuditVerdict.FAIL, result=None, status=RunStatus.FAILED) for i in range(2)]
    assert "2 of 7 specifications were excluded as invalid." in _build(recs).headline.summary

    none_valid = [make_record(i, verdict=AuditVerdict.FAIL, result=None, status=RunStatus.FAILED) for i in range(4)]
    text = _build(none_valid).headline.summary
    assert "None of the 4" in text and "very low" in text

    sensitive = [make_record(i, effect=(3.0 if i % 2 else 0.1), p=(0.001 if i % 2 else 0.7), outlier=("iqr_filter" if i % 2 else "none")) for i in range(10)]
    assert "outlier handling" in _build(sensitive).headline.summary

    tie = [make_record(i, effect=2.0) for i in range(3)] + [make_record(3 + i, effect=0.1, p=0.8) for i in range(3)]
    assert "tied" in _build(tie).headline.summary


def test_audit_overview_summary():
    audits = [_audit(), _audit("PASS_WITH_WARNING", warnings=["small_sample: n=20"]), _audit("PASS_WITH_WARNING", warnings=["small_sample: n=20"]),
              _audit("FAIL", llm="skipped", repro="skipped", reasons=["execution_succeeded: did not run"])]  # fmt: skip
    o = summarize_audits(audits)
    assert o.audited_runs == 4 and o.verdicts == {"PASS": 1, "PASS_WITH_WARNING": 2, "FAIL": 1} and o.pass_rate == 75.0
    assert o.llm_reviews == {"completed": 3, "skipped": 1} and o.reproducibility == {"verified": 3, "skipped": 1}
    assert o.top_warnings[0].text == "small_sample: n=20" and o.top_warnings[0].count == 2
    assert o.top_failure_reasons[0].count == 1
    assert summarize_audits([]).pass_rate == 0.0


def test_summary_function_directly_for_empty_effect():
    recs = [make_record(0, verdict=AuditVerdict.FAIL, result=None, status=RunStatus.FAILED)]
    rel = compute_reliability(AID, recs, 50, None, None)
    assert "could not be assessed" in headline_summary(rel, supporting_runs(recs, rel))
