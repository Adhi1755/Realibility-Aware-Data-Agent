import pytest

from app.api.deps import get_auditor_llm_client
from app.core.config import get_settings
from app.core.exceptions import AnalysisExecutionError, LLMError
from app.schemas.audit import AuditRequest
from app.services.analysis_executor import execute_analysis
from app.services.audit_service import AuditService
from app.services.auditor import MethodologicalAuditor
from app.services.llm import AnthropicLLMClient
from tests.fakes import ReviewLLM, plan_dict

QUESTION = "Does advertising expenditure significantly affect sales?"
PLAN = dict(method="multiple_linear_regression", covariates=["age", "income"])


async def _multiverse(client, llm, data, **cfg) -> str:
    ds = (await client.post("/api/v1/datasets/upload", files={"file": ("d.csv", data, "text/csv")})).json()["id"]
    llm.responses = [plan_dict(**PLAN)]
    aid = (await client.post("/api/v1/analyses", json={"dataset_id": ds, "question": QUESTION})).json()["id"]
    r = await client.post(f"/api/v1/analyses/{aid}/multiverse", json={"wait": True, **cfg})
    assert r.status_code == 200, r.text
    return aid


async def _audit(client, aid, **body):
    return await client.post(f"/api/v1/analyses/{aid}/audit", json=body)


async def _get(client, path, **params):
    r = await client.get(path, params=params)
    assert r.status_code == 200, r.text
    return r.json()


async def test_full_pipeline_stable_positive(client, llm, multi_csv, audit_llm):
    aid = await _multiverse(client, llm, multi_csv)
    r = await _audit(client, aid)
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["audited_runs"] == 24 and s["verdicts"] == {"PASS": 24, "PASS_WITH_WARNING": 0, "FAIL": 0}
    assert s["llm_reviews"]["completed"] == 24 and s["reproducibility"]["verified"] == 24
    assert s["run_statuses"] == {"audited": 24} and len(audit_llm.calls) == 24

    audits = await _get(client, f"/api/v1/analyses/{aid}/audits")
    assert audits["total"] == 24
    first = audits["items"][0]
    assert first["verdict"] == "PASS" and first["llm_model"] == "fake-auditor"
    assert first["llm_review"]["verdict"] == "PASS" and first["reproducibility"]["status"] == "verified"
    names = {c["name"] for c in first["checks"]}
    assert {"dataset_exists", "variables_exist", "variable_types_compatible", "execution_succeeded", "result_present",
            "p_value_valid", "effect_finite", "sample_size_valid", "confidence_interval_valid", "reproducible"} <= names  # fmt: skip
    assert (await _get(client, f"/api/v1/analyses/{aid}/audits", verdict="FAIL"))["total"] == 0

    runs = (await _get(client, f"/api/v1/analyses/{aid}/runs"))["items"]
    one = await _get(client, f"/api/v1/runs/{runs[5]['id']}/audit")
    assert one["run_id"] == runs[5]["id"] and one["analysis_id"] == aid
    assert all(r["status"] == "audited" for r in runs)

    rel = await _get(client, f"/api/v1/analyses/{aid}/reliability")
    assert rel["total_runs"] == rel["valid_runs"] == 24 and rel["invalid_runs"] == 0
    assert rel["dominant_conclusion"] == "positive" and rel["conclusion_stability"] == 100.0
    assert rel["audit"]["pass_rate"] == 100.0 and rel["data_quality_score"] > 0
    assert rel["reliability_score"] >= 75 and rel["classification"] in ("HIGH", "VERY_HIGH")
    assert [c["name"] for c in rel["components"]][:2] == ["Conclusion agreement", "Significance stability"]
    assert abs(sum(c["weight"] for c in rel["components"]) - 1) < 1e-9
    assert rel["effect"]["minimum"] <= rel["effect"]["median"] <= rel["effect"]["maximum"]
    assert "not scientifically validated" in rel["disclaimer"] and "score =" in rel["formula"]

    sens = await _get(client, f"/api/v1/analyses/{aid}/sensitivity")
    assert sens["valid_runs"] == 24 and {d["dimension"] for d in sens["dimensions"]} == {"covariates", "outlier_strategy", "standard_error", "model"}
    assert sens["main_sensitivity_factor"] == rel["main_sensitivity_factor"]
    assert sens["main_sensitivity_factor"] == "outlier_strategy"  # the planted outlier (sales=900)

    curve = await _get(client, f"/api/v1/analyses/{aid}/specification-curve")
    eff = [p["effect"] for p in curve["points"]]
    assert len(eff) == 24 and eff == sorted(eff) and curve["excluded"] == []
    assert curve["points"][0]["choices"]["outlier_strategy"] and curve["effect_measure"] == "regression_coefficient"


async def test_weights_can_be_overridden_and_must_sum_to_one(client, llm, multi_csv):
    aid = await _multiverse(client, llm, multi_csv, max_runs=6)
    assert (await _audit(client, aid)).status_code == 200
    ok = await _get(client, f"/api/v1/analyses/{aid}/reliability", w_conclusion=0, w_significance=0, w_effect=0, w_audit=0, w_quality=1)
    assert ok["reliability_score"] == ok["data_quality_score"] and ok["config"]["data_quality"] == 1
    bad = await client.get(f"/api/v1/analyses/{aid}/reliability", params={"w_conclusion": 0.9})
    assert bad.status_code == 422 and "sum to 1" in bad.json()["error"]["message"]


async def test_ordering_and_missing_resources(client, llm, multi_csv, ads_csv):
    missing = "00000000-0000-0000-0000-000000000000"
    for path in ("audits", "reliability", "sensitivity", "specification-curve"):
        assert (await client.get(f"/api/v1/analyses/{missing}/{path}")).status_code == 404
    assert (await _audit(client, missing)).status_code == 404
    assert (await client.get(f"/api/v1/runs/{missing}/audit")).status_code == 404

    ds = (await client.post("/api/v1/datasets/upload", files={"file": ("d.csv", multi_csv, "text/csv")})).json()["id"]
    llm.responses = [plan_dict(**PLAN)]
    aid = (await client.post("/api/v1/analyses", json={"dataset_id": ds, "question": QUESTION})).json()["id"]
    assert (await _audit(client, aid)).status_code == 409  # no multiverse yet
    assert (await client.get(f"/api/v1/analyses/{aid}/reliability")).status_code == 409

    await client.post(f"/api/v1/analyses/{aid}/multiverse", json={"wait": True, "max_runs": 5})
    r = await client.get(f"/api/v1/analyses/{aid}/reliability")
    assert r.status_code == 409 and "not been audited" in r.json()["error"]["message"]
    runs = (await _get(client, f"/api/v1/analyses/{aid}/runs"))["items"]
    assert (await client.get(f"/api/v1/runs/{runs[0]['id']}/audit")).status_code == 404  # not audited yet


async def test_execution_failures_stay_failures_and_skip_the_llm(client, llm, multi_csv, spec_runner, audit_llm):
    def flaky(df, plan, options):
        if options.outlier_strategy.value == "winsorize":
            raise AnalysisExecutionError("forced", details={"code": "zero_variance"})
        return execute_analysis(df, plan, options)

    spec_runner.compute = flaky
    aid = await _multiverse(client, llm, multi_csv)
    s = (await _audit(client, aid)).json()
    assert s["verdicts"]["FAIL"] == 8 and s["verdicts"]["PASS"] == 16
    assert s["run_statuses"] == {"audited": 16, "failed": 8}  # execution failures stay FAILED
    assert s["llm_reviews"] == {"completed": 16, "skipped": 8, "unavailable": 0}
    assert len(audit_llm.calls) == 16  # the LLM is never consulted about failed runs

    failed = (await _get(client, f"/api/v1/analyses/{aid}/audits", verdict="FAIL"))["items"]
    assert len(failed) == 8
    for a in failed:
        assert a["llm_review"] is None and a["llm_status"] == "skipped"
        assert any("execution_succeeded" in r for r in a["failure_reasons"])

    rel = await _get(client, f"/api/v1/analyses/{aid}/reliability")
    assert rel["total_runs"] == 24 and rel["valid_runs"] == 16 and rel["failed_runs"] == 8 and rel["rejected_runs"] == 0
    assert rel["audit"]["pass_rate"] == pytest.approx(16 / 24 * 100, abs=0.01)
    curve = await _get(client, f"/api/v1/analyses/{aid}/specification-curve")
    assert len(curve["points"]) == 16 and len(curve["excluded"]) == 8 and curve["excluded"][0]["reasons"]


async def test_llm_fail_rejects_run_and_changes_reliability(client, llm, multi_csv, audit_llm):
    audit_llm.fail_when = lambda prompt: '"outlier_strategy": "winsorize"' in prompt
    aid = await _multiverse(client, llm, multi_csv)
    s = (await _audit(client, aid)).json()
    assert s["verdicts"]["FAIL"] == 8 and s["run_statuses"] == {"audited": 16, "rejected": 8}
    rejected = (await _get(client, f"/api/v1/analyses/{aid}/runs", status="rejected"))["items"]
    assert len(rejected) == 8 and all(r["result"] for r in rejected)  # executed fine, but rejected by review
    a = (await _get(client, f"/api/v1/analyses/{aid}/audits", verdict="FAIL"))["items"][0]
    assert a["deterministic_verdict"] == "PASS" and a["verdict"] == "FAIL" and a["llm_review"]["verdict"] == "FAIL"
    rel = await _get(client, f"/api/v1/analyses/{aid}/reliability")
    assert rel["rejected_runs"] == 8 and rel["valid_runs"] == 16
    curve = await _get(client, f"/api/v1/analyses/{aid}/specification-curve")
    assert all(p["choices"]["outlier_strategy"] != "winsorize" for p in curve["points"])


async def test_llm_warning_makes_pass_with_warning_but_stays_valid(client, llm, multi_csv, audit_llm):
    audit_llm.warn_when = lambda prompt: '"outlier_strategy": "iqr_filter"' in prompt
    aid = await _multiverse(client, llm, multi_csv)
    s = (await _audit(client, aid)).json()
    assert s["verdicts"] == {"PASS": 16, "PASS_WITH_WARNING": 8, "FAIL": 0}
    rel = await _get(client, f"/api/v1/analyses/{aid}/reliability")
    assert rel["valid_runs"] == 24 and rel["audit"]["passed_with_warning"] == 8


@pytest.mark.parametrize(
    "llm_factory",
    [
        lambda: ReviewLLM(error=LLMError("down")),
        lambda: ReviewLLM(raw={"verdict": "PASS"}),
        lambda: AnthropicLLMClient(None, "m"),
    ],
    ids=["provider-error", "malformed", "not-configured"],
)
async def test_llm_unavailable_does_not_fail_runs(client, llm, multi_csv, llm_factory):
    client._transport.app.dependency_overrides[get_auditor_llm_client] = llm_factory
    aid = await _multiverse(client, llm, multi_csv, max_runs=6)
    s = (await _audit(client, aid)).json()
    assert s["llm_reviews"]["unavailable"] == 6 and s["verdicts"]["FAIL"] == 0
    a = (await _get(client, f"/api/v1/analyses/{aid}/audits"))["items"][0]
    assert a["llm_status"] == "unavailable" and a["llm_error"] and a["verdict"] == "PASS"  # unavailability is flagged, not penalised
    assert any("unavailable" in w for w in a["warnings"])


async def test_audit_options_and_reaudit_replaces(client, llm, multi_csv, audit_llm):
    aid = await _multiverse(client, llm, multi_csv, max_runs=6)
    s = (await _audit(client, aid, llm_review=False, reproducibility=False)).json()
    assert s["llm_reviews"]["skipped"] == 6 and s["reproducibility"]["skipped"] == 6 and not audit_llm.calls
    assert s["verdicts"]["PASS"] == 6
    s = (await _audit(client, aid)).json()  # re-audit with everything on
    assert s["llm_reviews"]["completed"] == 6
    assert (await _get(client, f"/api/v1/analyses/{aid}/audits"))["total"] == 6  # replaced, not duplicated
    assert (await _audit(client, aid, surprise=1)).status_code == 422


async def _service(session_factory, storage, compute, llm=None):
    session = session_factory()
    s = await session.__aenter__()
    return s, AuditService(s, storage, MethodologicalAuditor(llm or ReviewLLM()), get_settings(), compute=compute)


async def test_reproducibility_failure_rejects_runs_even_if_llm_would_pass(client, llm, multi_csv, session_factory, storage):
    aid = await _multiverse(client, llm, multi_csv, max_runs=6)

    def drifting(df, plan, options):
        r = execute_analysis(df, plan, options)
        return r.model_copy(update={"effect_estimate": r.effect_estimate + 0.5})

    reviewer = ReviewLLM()  # would answer PASS to everything it is asked
    session, service = await _service(session_factory, storage, drifting, reviewer)
    try:
        import uuid

        s = await service.audit_analysis(uuid.UUID(aid), AuditRequest())
    finally:
        await session.__aexit__(None, None, None)
    assert s.verdicts["FAIL"] == 6 and s.reproducibility["mismatch"] == 6
    assert s.run_statuses == {"rejected": 6} and not reviewer.calls  # LLM never gets to override
    a = (await _get(client, f"/api/v1/analyses/{aid}/audits"))["items"][0]
    assert a["verdict"] == "FAIL" and a["reproducibility"]["status"] == "mismatch"
    assert a["reproducibility"]["mismatched_fields"]

    rel = await _get(client, f"/api/v1/analyses/{aid}/reliability")
    assert rel["valid_runs"] == 0 and rel["reliability_score"] == 0 and rel["classification"] == "VERY_LOW"
    assert rel["conclusion_stability"] is None and rel["effect"] is None and rel["rejected_runs"] == 6


async def test_all_runs_invalid_end_to_end(client, llm, multi_csv, spec_runner):
    def broken(*_):
        raise RuntimeError("always")

    spec_runner.compute = broken
    aid = await _multiverse(client, llm, multi_csv, max_runs=6)
    s = (await _audit(client, aid)).json()
    assert s["verdicts"]["FAIL"] == 6
    rel = await _get(client, f"/api/v1/analyses/{aid}/reliability")
    assert rel["valid_runs"] == 0 and rel["invalid_runs"] == 6 and rel["reliability_score"] == 0.0
    sens = await _get(client, f"/api/v1/analyses/{aid}/sensitivity")
    assert sens["valid_runs"] == 0 and sens["main_sensitivity_factor"] is None
    curve = await _get(client, f"/api/v1/analyses/{aid}/specification-curve")
    assert curve["points"] == [] and len(curve["excluded"]) == 6 and curve["summary"]["effect_median"] is None


async def test_dataset_file_missing_fails_audits(client, llm, multi_csv, storage):
    aid = await _multiverse(client, llm, multi_csv, max_runs=4)
    for f in storage.upload_dir.iterdir():
        f.unlink()
    s = (await _audit(client, aid)).json()
    assert s["verdicts"]["FAIL"] == 4
    a = (await _get(client, f"/api/v1/analyses/{aid}/audits"))["items"][0]
    assert any("dataset_exists" in r for r in a["failure_reasons"])


async def test_llm_review_cap_limits_calls_but_not_deterministic_checks(client, llm, multi_csv, audit_llm, monkeypatch):
    monkeypatch.setattr(get_settings(), "audit_llm_max_reviews", 5)
    aid = await _multiverse(client, llm, multi_csv)
    s = (await _audit(client, aid)).json()
    assert s["llm_reviews"] == {"completed": 5, "skipped": 19, "unavailable": 0} and len(audit_llm.calls) == 5
    assert s["verdicts"]["FAIL"] == 0 and s["reproducibility"]["verified"] == 24  # every run still fully checked
    audits = (await _get(client, f"/api/v1/analyses/{aid}/audits"))["items"]
    assert audits[0]["llm_status"] == "completed"  # the baseline (run 0) is always reviewed first
    assert "AUDIT_LLM_MAX_REVIEWS" in next(a for a in audits if a["llm_status"] == "skipped")["llm_error"]


async def test_audit_reports_progress_after_every_run(session_factory, storage, client, llm, multi_csv):
    import uuid

    aid = await _multiverse(client, llm, multi_csv, max_runs=6)
    seen = []

    async def record(done, total):
        seen.append((done, total))

    session = session_factory()
    s = await session.__aenter__()
    try:
        svc = AuditService(s, storage, MethodologicalAuditor(ReviewLLM()), get_settings())
        await svc.audit_analysis(uuid.UUID(aid), AuditRequest(), on_progress=record)
    finally:
        await session.__aexit__(None, None, None)
    assert seen[0] == (0, 6) and seen[-1] == (6, 6) and len(seen) == 7
    assert [d for d, _ in seen] == sorted(d for d, _ in seen)  # monotonic
