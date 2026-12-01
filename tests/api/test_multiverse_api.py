import asyncio
import time

import pytest

from app.core.exceptions import AnalysisExecutionError
from app.services.analysis_executor import execute_analysis
from tests.fakes import plan_dict

QUESTION = "Does advertising expenditure significantly affect sales?"
MULTI_PLAN = dict(method="multiple_linear_regression", covariates=["age", "income"])


async def _analysis(client, llm, data, **plan) -> str:
    ds = (await client.post("/api/v1/datasets/upload", files={"file": ("d.csv", data, "text/csv")})).json()["id"]
    llm.responses = [plan_dict(**plan)]
    r = await client.post("/api/v1/analyses", json={"dataset_id": ds, "question": QUESTION})
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def _start(client, analysis_id, **cfg):
    return await client.post(f"/api/v1/analyses/{analysis_id}/multiverse", json={"wait": True, **cfg})


async def _runs(client, analysis_id, **params):
    r = await client.get(f"/api/v1/analyses/{analysis_id}/runs", params=params)
    assert r.status_code == 200
    return r.json()


async def test_small_multiverse_end_to_end(client, llm, multi_csv):
    aid = await _analysis(client, llm, multi_csv, **MULTI_PLAN)
    primary = (await client.get(f"/api/v1/analyses/{aid}")).json()["result"]

    r = await _start(client, aid)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["multiverse_status"] == "completed" and body["total_runs"] == 24
    assert body["counts"]["completed"] == 24 and body["counts"]["failed"] == 0
    assert body["generation"]["candidates"] == 24 and not body["generation"]["truncated"]

    runs = await _runs(client, aid)
    assert runs["total"] == 24
    items = runs["items"]
    assert [i["run_index"] for i in items] == list(range(24))
    assert len({i["spec_hash"] for i in items}) == 24
    assert all(i["status"] == "completed" and i["result"] and i["duration_ms"] > 0 for i in items)
    assert all(i["started_at"] and i["finished_at"] for i in items)

    # run 0 is the plan's own specification and must equal the Phase 2 primary result
    base = items[0]
    assert base["is_baseline"] and sum(i["is_baseline"] for i in items) == 1
    assert base["result"]["effect_estimate"] == pytest.approx(primary["effect_estimate"])
    assert base["result"]["p_value"] == pytest.approx(primary["p_value"])

    # the variations really changed something
    estimates = {round(i["result"]["effect_estimate"], 6) for i in items}
    assert len(estimates) > 5
    hc3 = next(i for i in items if i["specification"]["standard_error"] == "HC3" and i["specification"]["outlier_strategy"] == "none" and i["specification"]["covariates"] == ["age", "income"])
    assert hc3["result"]["effect_estimate"] == pytest.approx(base["result"]["effect_estimate"])
    assert hc3["result"]["standard_error"] != pytest.approx(base["result"]["standard_error"])
    assert any(i["result"]["rows_dropped_outliers"] > 0 for i in items)

    one = await client.get(f"/api/v1/runs/{items[3]['id']}")
    assert one.status_code == 200 and one.json()["id"] == items[3]["id"]

    st = (await client.get(f"/api/v1/analyses/{aid}/status")).json()
    assert st["multiverse_status"] == "completed" and st["progress"] == 1.0 and st["finished_runs"] == 24
    assert st["analysis_status"] == "completed"
    assert (await client.get(f"/api/v1/analyses/{aid}")).json()["multiverse_status"] == "completed"


async def test_max_and_min_runs(client, llm, multi_csv):
    aid = await _analysis(client, llm, multi_csv, **MULTI_PLAN)
    r = await _start(client, aid, max_runs=7)
    assert r.json()["total_runs"] == 7 and r.json()["generation"]["truncated"]
    assert (await _runs(client, aid, status="completed"))["total"] == 7
    assert (await _runs(client, aid, limit=3, offset=5))["items"][0]["run_index"] == 5

    r = await _start(client, aid, replace=True, min_runs=100, max_runs=200)
    assert r.status_code == 422 and r.json()["error"]["code"] == "insufficient_specifications"
    r = await _start(client, aid, replace=True, max_runs=10_000)
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_multiverse_config"


async def test_default_maximum_is_30(client, llm, multi_csv):
    aid = await _analysis(client, llm, multi_csv, **MULTI_PLAN)
    r = await _start(client, aid, candidate_covariates=[])
    assert r.json()["generation"]["max_runs"] == 30
    r = await _start(client, aid, replace=True, outlier_strategies=["none", "iqr_filter", "winsorize", "zscore_filter"])
    assert r.json()["generation"]["candidates"] == 32 and r.json()["total_runs"] == 30


async def test_restart_requires_replace(client, llm, multi_csv):
    aid = await _analysis(client, llm, multi_csv, **MULTI_PLAN)
    assert (await _start(client, aid, max_runs=6)).status_code == 200
    r = await _start(client, aid)
    assert r.status_code == 409
    r = await _start(client, aid, replace=True, max_runs=5)
    assert r.status_code == 200 and (await _runs(client, aid))["total"] == 5


async def test_invalid_requests(client, llm, multi_csv):
    aid = await _analysis(client, llm, multi_csv, **MULTI_PLAN)
    r = await _start(client, aid, candidate_covariates=["ghost"])
    assert r.status_code == 422 and r.json()["error"]["details"][0]["code"] == "unknown_column"
    assert (await _start(client, aid, outlier_strategies=["drop_everything"])).status_code == 422
    assert (await _start(client, aid, surprise=1)).status_code == 422
    assert (await _runs(client, aid))["total"] == 0  # nothing was queued

    missing = "00000000-0000-0000-0000-000000000000"
    assert (await _start(client, missing)).status_code == 404
    assert (await client.get(f"/api/v1/analyses/{missing}/runs")).status_code == 404
    assert (await client.get(f"/api/v1/analyses/{missing}/status")).status_code == 404
    assert (await client.get(f"/api/v1/runs/{missing}")).status_code == 404


async def test_multiverse_requires_completed_analysis(client, llm, multi_csv):
    ds = (await client.post("/api/v1/datasets/upload", files={"file": ("d.csv", multi_csv, "text/csv")})).json()["id"]
    llm.responses = [plan_dict(target_variable="ghost")]
    failed = (await client.post("/api/v1/analyses", json={"dataset_id": ds, "question": QUESTION})).json()
    r = await _start(client, failed["error"]["analysis_id"])
    assert r.status_code == 409


async def test_failed_individual_runs_do_not_crash_the_multiverse(client, llm, multi_csv, spec_runner):
    def flaky(df, plan, options):
        if options.outlier_strategy.value == "winsorize":
            raise AnalysisExecutionError("forced failure", details={"code": "zero_variance", "column": "age"})
        if options.outlier_strategy.value == "iqr_filter" and options.standard_error.value == "HC3":
            raise RuntimeError("unexpected")
        return execute_analysis(df, plan, options)

    spec_runner.compute = flaky
    aid = await _analysis(client, llm, multi_csv, **MULTI_PLAN)
    body = (await _start(client, aid)).json()
    assert body["multiverse_status"] == "completed"
    assert body["counts"]["completed"] == 12 and body["counts"]["failed"] == 12

    failed = (await _runs(client, aid, status="failed"))["items"]
    by_code = {i["error_code"] for i in failed}
    assert by_code == {"zero_variance", "internal_error"}
    for i in failed:
        assert i["result"] is None and i["error_message"] and i["duration_ms"] is not None
    assert next(i for i in failed if i["error_code"] == "zero_variance")["error_details"]["column"] == "age"
    assert next(i for i in failed if i["error_code"] == "internal_error")["error_details"]["exception"] == "RuntimeError"
    assert all(i["result"] for i in (await _runs(client, aid, status="completed"))["items"])


async def test_all_runs_failing_marks_multiverse_failed(client, llm, multi_csv, spec_runner):
    def broken(*_):
        raise RuntimeError("always")

    spec_runner.compute = broken
    aid = await _analysis(client, llm, multi_csv, **MULTI_PLAN)
    body = (await _start(client, aid, max_runs=6)).json()
    assert body["multiverse_status"] == "failed" and body["counts"]["failed"] == 6


async def test_run_timeout_is_recorded(client, llm, multi_csv, spec_runner):
    def slow(*_):
        time.sleep(0.4)

    spec_runner.compute, spec_runner.timeout_seconds = slow, 0.05
    aid = await _analysis(client, llm, multi_csv, **MULTI_PLAN)
    body = (await _start(client, aid, max_runs=4)).json()
    assert body["counts"]["failed"] == 4
    assert {i["error_code"] for i in (await _runs(client, aid))["items"]} == {"run_timeout"}


async def _wait_idle(client, aid, timeout=15.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        st = (await client.get(f"/api/v1/analyses/{aid}/status")).json()
        if st["multiverse_status"] != "running" and st["counts"]["running"] == 0:
            return st
        await asyncio.sleep(0.05)
    raise AssertionError("multiverse did not settle")


async def test_background_execution_progress(client, llm, multi_csv):
    aid = await _analysis(client, llm, multi_csv, **MULTI_PLAN)
    r = await client.post(f"/api/v1/analyses/{aid}/multiverse", json={"max_runs": 12})
    assert r.status_code == 202 and r.json()["total_runs"] == 12
    st = await _wait_idle(client, aid)
    assert st["counts"]["completed"] == 12 and st["multiverse_status"] == "completed"
    assert st["multiverse_finished_at"] is not None


async def test_cancellation(client, llm, multi_csv, spec_runner, dispatcher):
    def slow(df, plan, options):
        time.sleep(0.25)
        return execute_analysis(df, plan, options)

    spec_runner.compute = slow
    dispatcher.runner.max_concurrency = 1
    aid = await _analysis(client, llm, multi_csv, **MULTI_PLAN)
    assert (await client.post(f"/api/v1/analyses/{aid}/multiverse", json={"max_runs": 8})).status_code == 202
    await asyncio.sleep(0.1)  # let the first run start

    r = await client.post(f"/api/v1/analyses/{aid}/multiverse/cancel")
    assert r.status_code == 200 and r.json()["multiverse_status"] == "cancelled"
    st = await _wait_idle(client, aid)
    assert st["multiverse_status"] == "cancelled"  # the finishing job must not overwrite it
    cancelled = [i for i in (await _runs(client, aid, status="failed"))["items"] if i["error_code"] == "cancelled"]
    assert len(cancelled) >= 5
    assert st["counts"]["completed"] >= 1  # the in-flight run was allowed to finish

    assert (await client.post(f"/api/v1/analyses/{aid}/multiverse/cancel")).status_code == 409
