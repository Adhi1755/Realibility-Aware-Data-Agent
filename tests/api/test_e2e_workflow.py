"""The complete RADA journey through the public API only (LLM calls are scripted)."""

import asyncio
import time

from tests.fakes import plan_dict

QUESTION = "Does advertising expenditure significantly affect sales?"


async def test_complete_rada_journey(client, llm, audit_llm, multi_csv, storage):
    # 1. dataset: upload + profile + quality score
    up = await client.post("/api/v1/datasets/upload", files={"file": ("sales.csv", multi_csv, "text/csv")})
    assert up.status_code == 201
    dataset = up.json()
    profile = (await client.get(f"/api/v1/datasets/{dataset['id']}/profile")).json()
    assert dataset["row_count"] == 120 and {c["name"] for c in profile["columns"]} == {"advertising", "sales", "age", "income"}
    assert 0 < dataset["quality_score"] <= 100

    # 2. question (the planner runs inside the workflow)
    llm.responses = [plan_dict(method="multiple_linear_regression", covariates=["age", "income"])]
    created = await client.post("/api/v1/analyses", json={"dataset_id": dataset["id"], "question": QUESTION, "plan_now": False})
    assert created.status_code == 201
    aid = created.json()["id"]

    # 3. start the whole workflow and follow it to the end
    started = await client.post(f"/api/v1/analyses/{aid}/run", json={})
    assert started.status_code == 202 and started.json()["job_id"]
    seen_states, deadline = [], time.monotonic() + 30
    while time.monotonic() < deadline:
        st = (await client.get(f"/api/v1/analyses/{aid}/status")).json()
        if not seen_states or seen_states[-1] != st["workflow_state"]:
            seen_states.append(st["workflow_state"])
        if st["workflow_state"] in ("completed", "failed", "cancelled"):
            break
        await asyncio.sleep(0.01)
    assert st["workflow_state"] == "completed", st
    order = ["created", "planning", "primary_analysis", "generating_specifications", "running_multiverse", "auditing", "calculating_reliability", "completed"]
    assert [s for s in order if s in seen_states] == seen_states  # states only ever move forward

    # 4. every stage left its artefacts
    analysis = (await client.get(f"/api/v1/analyses/{aid}")).json()
    assert analysis["status"] == "completed" and analysis["multiverse_status"] == "completed"
    assert analysis["plan"]["method"] == "multiple_linear_regression" and analysis["result"]["significant"] is True
    runs = (await client.get(f"/api/v1/analyses/{aid}/runs", params={"limit": 100})).json()
    assert runs["total"] == 24 and all(r["status"] == "audited" for r in runs["items"])
    audits = (await client.get(f"/api/v1/analyses/{aid}/audits")).json()
    assert audits["total"] == 24 and all(a["verdict"] == "PASS" for a in audits["items"])

    # 5. the single report the frontend needs - nothing to compute client-side
    report = (await client.get(f"/api/v1/analyses/{aid}/report")).json()
    h = report["headline"]
    assert report["question"] == QUESTION and report["primary_result"]["effect_measure"] == "regression_coefficient"
    assert 0 <= h["reliability_score"] <= 100 and h["reliability_level"] in ("HIGH", "VERY_HIGH")
    assert h["conclusion_stability"] == 100.0 and h["valid_runs"] == 24 and h["supporting_runs"] == 24
    assert report["reliability"]["effect"]["minimum"] == h["effect_min"] and report["reliability"]["effect"]["maximum"] == h["effect_max"]
    assert report["audit"]["verdicts"] == {"PASS": 24, "PASS_WITH_WARNING": 0, "FAIL": 0}
    assert report["sensitivity"]["main_sensitivity_factor"] == h["main_sensitivity_factor"] == "outlier_strategy"
    curve = report["specification_curve"]
    assert [p["rank"] for p in curve["points"]] == list(range(1, 25)) and curve["dimensions"]
    assert sum(c["points"] for c in report["reliability"]["components"]) - h["reliability_score"] < 0.05

    # 6. provenance links the whole lineage together
    prov = (await client.get(f"/api/v1/analyses/{aid}/provenance")).json()
    assert prov["dataset"]["id"] == dataset["id"] and prov["plan"] and len(prov["specifications"]) == 24
    assert len(prov["audits"]) == 24 and prov["reliability_calculation"]["reliability_score"] == h["reliability_score"]
    assert prov["jobs"][0]["state"] == "completed"

    # 7. reproduce it
    again = await client.post(f"/api/v1/analyses/{aid}/rerun", json={"wait": True})
    assert again.status_code == 200 and again.json()["workflow_state"] == "completed"
    job = (await client.get(f"/api/v1/analyses/{aid}/jobs")).json()["items"][0]
    assert job["kind"] == "rerun" and job["comparison"]["reproduced"] is True
    assert (await client.get(f"/api/v1/analyses/{aid}/report")).json()["headline"]["reliability_score"] == h["reliability_score"]

    # 8. history shows the finished analysis
    history = (await client.get("/api/v1/analyses")).json()
    assert history["items"][0]["id"] == aid and history["items"][0]["reliability_score"] == h["reliability_score"]
    assert (await client.get("/health/ready")).status_code == 200
