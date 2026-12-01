import asyncio
import hashlib
import time
import uuid

import pytest

from app.core.exceptions import AnalysisExecutionError
from app.services.analysis_executor import execute_analysis
from tests.fakes import plan_dict

QUESTION = "Does advertising expenditure significantly affect sales?"
PLAN = dict(method="multiple_linear_regression", covariates=["age", "income"])
TERMINAL = {"completed", "failed", "cancelled"}


async def _dataset(client, data) -> str:
    r = await client.post("/api/v1/datasets/upload", files={"file": ("d.csv", data, "text/csv")})
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def _deferred(client, llm, data, **plan) -> tuple[str, str]:
    """Dataset + analysis created WITHOUT calling the planner (workflow does it)."""
    ds = await _dataset(client, data)
    llm.responses = [plan_dict(**(plan or PLAN))]
    r = await client.post("/api/v1/analyses", json={"dataset_id": ds, "question": QUESTION, "plan_now": False})
    assert r.status_code == 201, r.text
    return ds, r.json()["id"]


async def _run(client, aid, **body):
    return await client.post(f"/api/v1/analyses/{aid}/run", json=body)


async def _status(client, aid):
    r = await client.get(f"/api/v1/analyses/{aid}/status")
    assert r.status_code == 200, r.text
    return r.json()


async def _wait(client, aid, states=TERMINAL, timeout=20.0):
    deadline = time.monotonic() + timeout
    seen = []
    while time.monotonic() < deadline:
        st = await _status(client, aid)
        seen.append(st)
        if st["workflow_state"] in states:
            return st, seen
        await asyncio.sleep(0.01)
    raise AssertionError(f"timeout; last state {seen[-1]['workflow_state']}")


# ---------------------------------------------------------------------------
async def test_deferred_analysis_does_not_call_the_planner(client, llm, multi_csv):
    _, aid = await _deferred(client, llm, multi_csv)
    body = (await client.get(f"/api/v1/analyses/{aid}")).json()
    assert body["status"] == "pending" and body["plan"] is None and body["result"] is None and not llm.calls
    st = await _status(client, aid)
    assert st["workflow_state"] == "created" and st["job_id"] is None and st["overall_progress"] == 0
    assert [s["status"] for s in st["steps"]] == ["pending"] * 6 and st["report_available"] is False
    assert (await client.get(f"/api/v1/analyses/{aid}/report")).status_code == 409


async def test_complete_workflow_with_wait(client, llm, multi_csv, audit_llm):
    _, aid = await _deferred(client, llm, multi_csv)
    r = await _run(client, aid, wait=True)
    assert r.status_code == 200, r.text
    st = r.json()
    assert st["workflow_state"] == "completed" and st["overall_progress"] == 1.0 and st["job_id"] and st["job_kind"] == "run"
    assert [s["step"] for s in st["steps"]] == [
        "planning", "primary_analysis", "generating_specifications", "running_multiverse", "auditing", "calculating_reliability",
    ]  # fmt: skip
    assert all(s["status"] == "completed" and s["progress"] == 1.0 for s in st["steps"])
    assert st["report_available"] and st["error_code"] is None and st["finished_at"]
    assert st["total_runs"] == 24 and st["counts"]["audited"] == 24  # Phase 3 fields are still there
    assert len(llm.calls) == 1 and len(audit_llm.calls) == 24

    rep = (await client.get(f"/api/v1/analyses/{aid}/report")).json()
    h = rep["headline"]
    assert rep["question"] == QUESTION and rep["analysis_id"] == aid and rep["job_id"] == st["job_id"]
    assert rep["primary_result"]["effect_estimate"] > 0 and rep["plan"]["method"] == "multiple_linear_regression"
    assert h["reliability_level"] in ("HIGH", "VERY_HIGH") and h["valid_runs"] == h["total_runs"] == 24
    assert h["conclusion_stability"] == 100.0 and h["supporting_runs"] == 24 and h["dominant_conclusion"] == "positive"
    assert h["effect_min"] <= h["effect_median"] <= h["effect_max"] and h["main_sensitivity_factor"] == "outlier_strategy"
    assert "24 of 24 valid" in h["summary"]
    assert rep["audit"]["verdicts"]["PASS"] == 24 and rep["audit"]["pass_rate"] == 100.0
    assert len(rep["specification_curve"]["points"]) == 24 and rep["sensitivity"]["dimensions"]
    assert rep["supporting_runs"]["count"] == 24 and rep["dataset"]["row_count"] == 120

    # the unified report equals what the individual Phase 4 endpoints compute
    live = (await client.get(f"/api/v1/analyses/{aid}/reliability")).json()
    assert live["reliability_score"] == rep["reliability"]["reliability_score"] == h["reliability_score"]
    assert (await client.get(f"/api/v1/analyses/{aid}/specification-curve")).json()["points"] == rep["specification_curve"]["points"]


async def test_background_run_reports_monotone_progress(client, llm, multi_csv):
    _, aid = await _deferred(client, llm, multi_csv)
    r = await _run(client, aid)
    assert r.status_code == 202
    first = r.json()
    assert first["job_id"] and first["workflow_state"] in ("created", "planning", "primary_analysis", "generating_specifications", "running_multiverse", "auditing", "calculating_reliability", "completed")
    final, seen = await _wait(client, aid)
    assert final["workflow_state"] == "completed"
    progress = [s["overall_progress"] for s in seen]
    assert progress == sorted(progress) and progress[-1] == 1.0
    assert (await client.get(f"/api/v1/analyses/{aid}/report")).status_code == 200


async def test_second_run_conflicts_while_active_and_after_completion(client, llm, multi_csv):
    _, aid = await _deferred(client, llm, multi_csv)
    assert (await _run(client, aid)).status_code == 202
    r = await _run(client, aid)
    assert r.status_code == 409 and r.json()["error"]["code"] == "conflict" and "job_id" in r.json()["error"]["details"]
    await _wait(client, aid)
    r = await _run(client, aid)
    assert r.status_code == 409 and "rerun" in r.json()["error"]["message"]


async def test_workflow_reuses_an_existing_plan_and_primary_result(client, llm, multi_csv):
    ds = await _dataset(client, multi_csv)
    llm.responses = [plan_dict(**PLAN)]
    aid = (await client.post("/api/v1/analyses", json={"dataset_id": ds, "question": QUESTION})).json()["id"]  # classic flow
    assert len(llm.calls) == 1
    st = (await _run(client, aid, wait=True)).json()
    assert st["workflow_state"] == "completed" and len(llm.calls) == 1  # planner not called again
    assert [s["status"] for s in st["steps"][:2]] == ["skipped", "skipped"]
    assert st["steps"][0]["detail"] == "Existing plan reused."


async def test_planning_failure_fails_the_job_and_can_be_restarted(client, llm, multi_csv):
    _, aid = await _deferred(client, llm, multi_csv)
    llm.responses = [plan_dict(predictor_variables=["adspend"])]
    st = (await _run(client, aid, wait=True)).json()
    assert st["workflow_state"] == "failed" and st["error_code"] == "invalid_analysis_plan"
    assert st["steps"][0]["status"] == "failed" and all(s["status"] == "pending" for s in st["steps"][1:])
    assert st["overall_progress"] < 0.1 and st["report_available"] is False
    assert (await client.get(f"/api/v1/analyses/{aid}")).json()["status"] == "failed"
    assert (await client.get(f"/api/v1/analyses/{aid}/report")).status_code == 409

    llm.responses = [plan_dict(**PLAN)]
    st = (await _run(client, aid, wait=True)).json()
    assert st["workflow_state"] == "completed"
    jobs = (await client.get(f"/api/v1/analyses/{aid}/jobs")).json()
    assert jobs["total"] == 2 and [j["state"] for j in jobs["items"]] == ["completed", "failed"]


async def test_specification_generation_failure(client, llm, multi_csv):
    _, aid = await _deferred(client, llm, multi_csv)
    st = (await _run(client, aid, wait=True, multiverse={"min_runs": 100, "max_runs": 200})).json()
    assert st["workflow_state"] == "failed" and st["error_code"] == "insufficient_specifications"
    assert st["steps"][2]["status"] == "failed" and st["steps"][1]["status"] == "completed"


async def test_cancellation(client, llm, multi_csv, spec_runner, dispatcher):
    def slow(df, plan, options):
        time.sleep(0.15)
        return execute_analysis(df, plan, options)

    spec_runner.compute = slow
    dispatcher.runner.max_concurrency = 1
    _, aid = await _deferred(client, llm, multi_csv)
    assert (await _run(client, aid)).status_code == 202
    await _wait(client, aid, {"running_multiverse"})
    r = await client.post(f"/api/v1/analyses/{aid}/cancel")
    assert r.status_code == 200 and r.json()["cancel_requested"] is True
    final, _ = await _wait(client, aid)
    assert final["workflow_state"] == "cancelled" and final["report_available"] is False
    assert final["steps"][3]["status"] == "cancelled"
    assert final["multiverse_status"] == "cancelled"
    assert (await client.get(f"/api/v1/analyses/{aid}/report")).status_code == 409
    assert (await client.post(f"/api/v1/analyses/{aid}/cancel")).status_code == 409  # nothing active


async def test_rerun_reproduces_the_report(client, llm, multi_csv, audit_llm):
    _, aid = await _deferred(client, llm, multi_csv)
    assert (await client.post(f"/api/v1/analyses/{aid}/rerun")).status_code == 409  # nothing to rerun yet
    await _run(client, aid, wait=True)
    first = (await client.get(f"/api/v1/analyses/{aid}/report")).json()
    planner_calls = len(llm.calls)

    r = await client.post(f"/api/v1/analyses/{aid}/rerun", json={"wait": True})
    assert r.status_code == 200 and r.json()["job_kind"] == "rerun" and r.json()["workflow_state"] == "completed"
    assert len(llm.calls) == planner_calls  # stored plan reused -> no LLM planning
    second = (await client.get(f"/api/v1/analyses/{aid}/report")).json()
    assert second["job_id"] != first["job_id"]
    assert second["headline"]["reliability_score"] == first["headline"]["reliability_score"]
    assert [p["effect"] for p in second["specification_curve"]["points"]] == [p["effect"] for p in first["specification_curve"]["points"]]

    jobs = (await client.get(f"/api/v1/analyses/{aid}/jobs")).json()["items"]
    rerun = next(j for j in jobs if j["kind"] == "rerun")
    cmp = rerun["comparison"]
    assert cmp["reproduced"] is True and cmp["max_abs_effect_difference"] == 0 and cmp["reliability_score_difference"] == 0
    assert cmp["same_dataset"] and cmp["same_plan"] and cmp["same_specification_set"] and cmp["matched_specifications"] == 24
    assert rerun["parent_job_id"] == first["job_id"] and rerun["seed"] == 42

    llm.responses = [plan_dict(**PLAN)]
    r = await client.post(f"/api/v1/analyses/{aid}/rerun", json={"reuse_plan": False, "wait": True})
    assert r.json()["workflow_state"] == "completed" and len(llm.calls) == planner_calls + 1  # re-planned
    assert (await client.get(f"/api/v1/analyses/{aid}/jobs")).json()["total"] == 3


async def test_reproducibility_metadata_is_stored(client, llm, multi_csv):
    ds, aid = await _deferred(client, llm, multi_csv)
    await _run(client, aid, wait=True, seed=7, multiverse={"max_runs": 6}, audit={"llm_review": False})
    job = (await client.get(f"/api/v1/analyses/{aid}/jobs")).json()["items"][0]
    rep = job["reproducibility"]
    assert job["seed"] == 7 and rep["seed"] == 7
    assert rep["dataset"]["sha256"] == hashlib.sha256(multi_csv).hexdigest() and rep["dataset"]["id"] == ds
    assert rep["environment"]["libraries"]["pandas"] and rep["environment"]["python"] and rep["environment"]["app_version"]
    assert rep["job_config"]["multiverse"]["max_runs"] == 6 and rep["job_config"]["audit"]["llm_review"] is False
    assert len(rep["plan_sha256"]) == 64 and len(rep["specification_set_sha256"]) == 64
    assert rep["settings"]["reliability_weights"]["conclusion"] == 0.30 and "api_key" not in str(rep).lower()
    report = (await client.get(f"/api/v1/analyses/{aid}/report")).json()
    assert report["reproducibility"]["plan_sha256"] == rep["plan_sha256"]
    assert report["headline"]["total_runs"] == 6 and report["audit"]["llm_reviews"] == {"skipped": 6}
    # default seed when none is given
    _, aid2 = await _deferred(client, llm, multi_csv)
    await _run(client, aid2, wait=True, multiverse={"max_runs": 4})
    assert (await client.get(f"/api/v1/analyses/{aid2}/jobs")).json()["items"][0]["seed"] == 42


async def test_reliability_weights_in_the_request(client, llm, multi_csv):
    _, aid = await _deferred(client, llm, multi_csv)
    w = dict(conclusion_agreement=0, significance_stability=0, effect_stability=0, audit_pass_rate=0, data_quality=1)
    await _run(client, aid, wait=True, multiverse={"max_runs": 6}, reliability=w)
    rep = (await client.get(f"/api/v1/analyses/{aid}/report")).json()
    assert rep["headline"]["reliability_score"] == rep["dataset"]["quality_score"]
    _, bad = await _deferred(client, llm, multi_csv)
    assert (await _run(client, bad, reliability={"conclusion_agreement": 0.9})).status_code == 422
    assert (await _run(client, bad, surprise=True)).status_code == 422


async def test_all_runs_invalid_still_produces_a_zero_report(client, llm, multi_csv, spec_runner):
    def broken(*_):
        raise AnalysisExecutionError("nope", details={"code": "zero_variance"})

    spec_runner.compute = broken
    _, aid = await _deferred(client, llm, multi_csv)
    st = (await _run(client, aid, wait=True, multiverse={"max_runs": 6})).json()
    assert st["workflow_state"] == "completed"
    h = (await client.get(f"/api/v1/analyses/{aid}/report")).json()["headline"]
    assert h["reliability_score"] == 0 and h["reliability_level"] == "VERY_LOW" and h["valid_runs"] == 0
    assert "None of the 6" in h["summary"]


async def test_provenance(client, llm, multi_csv):
    ds, aid = await _deferred(client, llm, multi_csv)
    pre = (await client.get(f"/api/v1/analyses/{aid}/provenance")).json()
    assert pre["plan"] is None and pre["specifications"] == [] and pre["reliability_calculation"] is None and pre["jobs"] == []

    await _run(client, aid, wait=True)
    p = (await client.get(f"/api/v1/analyses/{aid}/provenance")).json()
    assert p["dataset"]["id"] == ds and p["dataset"]["sha256"] == hashlib.sha256(multi_csv).hexdigest()
    assert p["profile"]["row_count"] == 120 and p["question"] == QUESTION and p["plan"]["target_variable"] == "sales"
    assert p["planner"]["model"] == "fake-model" and p["primary_analysis"]["status"] == "completed"
    assert p["primary_analysis"]["result"]["effect_estimate"] > 0
    assert p["multiverse"]["status"] == "completed" and p["multiverse"]["total_runs"] == 24
    assert p["multiverse"]["config"]["generation"]["candidates"] == 24
    assert len(p["specifications"]) == len(p["runs"]) == len(p["audits"]) == 24
    assert p["specifications"][0]["is_baseline"] and p["specifications"][0]["specification"]["target"] == "sales"
    assert p["runs"][0]["status"] == "audited" and p["audits"][0]["verdict"] == "PASS"
    calc = p["reliability_calculation"]
    assert calc["weights"]["conclusion_agreement"] == 0.30 and "score =" in calc["formula"] and len(calc["components"]) == 5
    assert calc["reliability_score"] == (await client.get(f"/api/v1/analyses/{aid}/report")).json()["headline"]["reliability_score"]
    assert len(p["jobs"]) == 1 and p["environment"]["libraries"]["pandas"] and p["links"]["report"].endswith("/report")


async def test_history_and_pagination(client, llm, multi_csv):
    ds, a1 = await _deferred(client, llm, multi_csv)
    _, a2 = await _deferred(client, llm, multi_csv)
    await _run(client, a1, wait=True, multiverse={"max_runs": 6})
    page = (await client.get("/api/v1/analyses", params={"limit": 1})).json()
    assert page["total"] == 2 and len(page["items"]) == 1 and page["limit"] == 1
    allp = (await client.get("/api/v1/analyses")).json()["items"]
    by_id = {i["id"]: i for i in allp}
    assert by_id[a1]["workflow_state"] == "completed" and by_id[a1]["reliability_score"] is not None and by_id[a1]["reliability_level"]
    assert by_id[a2]["workflow_state"] == "created" and by_id[a2]["reliability_score"] is None
    assert (await client.get("/api/v1/analyses", params={"dataset_id": ds})).json()["total"] == 1
    assert (await client.get("/api/v1/analyses", params={"offset": 5})).json()["items"] == []
    assert (await client.get("/api/v1/analyses", params={"limit": 0})).status_code == 422
    jobs = (await client.get(f"/api/v1/analyses/{a1}/jobs", params={"limit": 1, "offset": 0})).json()
    assert jobs["total"] == 1 and jobs["limit"] == 1


async def test_unknown_analysis_everywhere(client):
    missing = str(uuid.uuid4())
    for method, path in [
        ("post", "run"), ("post", "rerun"), ("post", "cancel"), ("get", "status"), ("get", "report"),
        ("get", "provenance"), ("get", "jobs"),
    ]:  # fmt: skip
        r = await getattr(client, method)(f"/api/v1/analyses/{missing}/{path}")
        assert r.status_code == 404, (method, path, r.text)
        assert r.json()["error"]["code"] == "not_found" and r.json()["request_id"]
    assert (await client.get("/api/v1/analyses/not-a-uuid/report")).status_code == 422


async def test_request_ids_propagate_to_jobs_and_errors(client, llm, multi_csv):
    _, aid = await _deferred(client, llm, multi_csv)
    r = await client.post(f"/api/v1/analyses/{aid}/run", json={"wait": True, "multiverse": {"max_runs": 4}}, headers={"X-Request-ID": "trace-abc-123"})
    assert r.headers["X-Request-ID"] == "trace-abc-123" and r.headers["X-Correlation-ID"] == "trace-abc-123"
    job = (await client.get(f"/api/v1/analyses/{aid}/jobs")).json()["items"][0]
    assert job["request_id"] == "trace-abc-123"
    r = await client.get(f"/api/v1/analyses/{uuid.uuid4()}/status", headers={"X-Correlation-ID": "corr-9"})
    assert r.headers["X-Request-ID"] == "corr-9" and r.json()["request_id"] == "corr-9"


async def test_status_exposes_step_counts_for_progress_ui(client, llm, multi_csv):
    _, aid = await _deferred(client, llm, multi_csv)
    st = (await _run(client, aid, wait=True, multiverse={"max_runs": 6})).json()
    by = {s["step"]: s for s in st["steps"]}
    assert (by["running_multiverse"]["done"], by["running_multiverse"]["total"]) == (6, 6)
    assert (by["auditing"]["done"], by["auditing"]["total"]) == (6, 6)
    job = (await client.get(f"/api/v1/analyses/{aid}/jobs")).json()["items"][0]
    assert job["steps"]["auditing"]["done"] == 6 and job["steps"]["auditing"]["total"] == 6
