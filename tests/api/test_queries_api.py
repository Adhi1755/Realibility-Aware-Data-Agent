"""Ask → verified answer → record → graph → rerun, through the HTTP API."""

import io
import uuid

import pandas as pd
import pytest

from tests.engine import data

pytestmark = pytest.mark.asyncio


def csv_bytes(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False).encode()


async def upload(client, df=None, name="sales.csv"):
    df = data.sales() if df is None else df
    r = await client.post("/api/v1/datasets/upload", files={"file": (name, csv_bytes(df), "text/csv")})
    assert r.status_code == 201, r.text
    return r.json()


async def ask(client, ds, q):
    r = await client.post(f"/api/v1/datasets/{ds['id']}/ask", json={"question": q})
    assert r.status_code == 200, r.text
    return r.json()


async def test_upload_records_content_fingerprint(client):
    import hashlib

    ds = await upload(client)
    assert ds["content_sha256"] == hashlib.sha256(csv_bytes(data.sales())).hexdigest()


async def test_ask_returns_verified_answer_with_full_evidence(client):
    ds = await upload(client)
    body = await ask(client, ds, "Which channel generated the highest revenue?")
    assert body["route"] == "query"
    ex = body["execution"]
    rec = ex["record"]
    assert ex["status"] == "verified" and rec["interpreter"]["source"] == "rules"
    assert rec["interpreter"]["fallback_reason"]
    assert rec["explanation"]["text"].startswith("Search had the highest total revenue: 900")
    assert rec["dataset"]["fingerprint"] == ds["content_sha256"] == ex["dataset_fingerprint"]
    assert rec["plan"]["group_by"] == "channel"
    assert {c["name"] for c in rec["columns_used"]} == {"channel", "revenue"}
    assert all(c["passed"] for c in rec["validation"]["checks"]) and any(c["independent"] for c in rec["validation"]["checks"])
    assert "No aggregation was specified" in rec["interpreter"]["note"]


async def test_execution_is_persisted_listed_and_graph_is_built_from_the_record(client):
    ds = await upload(client)
    ex = (await ask(client, ds, "total revenue excluding Email"))["execution"]
    assert ex["record"]["result"]["headline"]["value"] == 1250
    got = (await client.get(f"/api/v1/queries/{ex['id']}")).json()
    assert got["record"] == ex["record"]
    listing = (await client.get(f"/api/v1/datasets/{ds['id']}/queries")).json()
    assert listing["total"] == 1 and listing["items"][0]["id"] == ex["id"]
    g = (await client.get(f"/api/v1/queries/{ex['id']}/graph")).json()
    types = [n["type"] for n in g["nodes"]]
    assert types[0] == "dataset" and "filter" in types and "calculation" in types and "result" in types and "validation" in types
    assert any(n["type"] == "column" and n["label"] == "channel" for n in g["nodes"])
    ids = {n["id"] for n in g["nodes"]}
    assert all(e["source"] in ids and e["target"] in ids for e in g["edges"])
    filt = next(n for n in g["nodes"] if n["type"] == "filter")
    assert filt["detail"]["rows_in"] == 12 and filt["detail"]["rows_out"] == 8


async def test_rerun_same_data_is_a_reproduction(client):
    ds = await upload(client)
    ex = (await ask(client, ds, "average revenue by channel"))["execution"]
    r = await client.post(f"/api/v1/queries/{ex['id']}/rerun")
    assert r.status_code == 200
    out = r.json()
    assert out["mode"] == "reproduction" and out["reproduced"] is True
    assert out["execution"]["rerun_of_id"] == ex["id"] and out["execution"]["id"] != ex["id"]
    assert out["fingerprint_original"] == out["fingerprint_current"]


async def test_rerun_against_other_dataset_is_not_called_a_reproduction(client):
    ds = await upload(client)
    changed = data.sales()
    changed.loc[0, "revenue"] = 999
    ds2 = await upload(client, changed, "sales_v2.csv")
    ex = (await ask(client, ds, "total revenue"))["execution"]
    out = (await client.post(f"/api/v1/queries/{ex['id']}/rerun", json={"against_dataset_id": ds2["id"]})).json()
    assert out["mode"] == "rerun_on_different_data" and out["reproduced"] is None
    assert out["original_value"] == 1750 and out["new_value"] == 1750 - 100 + 999
    assert out["fingerprint_original"] != out["fingerprint_current"]
    assert out["execution"]["dataset_id"] == ds2["id"]


async def test_rerun_when_source_file_is_gone_is_reported_not_faked(client, storage):
    ds = await upload(client)
    ex = (await ask(client, ds, "total revenue"))["execution"]
    storage.path_for(ds["stored_filename"]).unlink()
    out = (await client.post(f"/api/v1/queries/{ex['id']}/rerun")).json()
    assert out["mode"] == "not_reproducible" and out["reproduced"] is None and out["execution"] is None
    assert "no longer available" in out["reason"]
    assert (await client.get(f"/api/v1/queries/{ex['id']}")).status_code == 200  # the record itself is still readable


async def test_rerun_after_file_content_changed_on_disk_is_flagged_as_different_data(client, storage):
    ds = await upload(client)
    ex = (await ask(client, ds, "total revenue"))["execution"]
    path = storage.path_for(ds["stored_filename"])
    changed = data.sales()
    changed.loc[0, "revenue"] = 5
    path.write_bytes(csv_bytes(changed))
    out = (await client.post(f"/api/v1/queries/{ex['id']}/rerun")).json()
    assert out["mode"] == "rerun_on_different_data" and out["new_value"] == 1655


async def test_unsupported_and_unclear_questions_are_recorded_honestly(client):
    ds = await upload(client)
    body = await ask(client, ds, "total sales by region")
    assert body["route"] == "clarify" and "region" in body["message"]
    assert body["execution"]["status"] == "unsupported" and body["execution"]["record"]["result"] is None
    assert body["execution"]["record"]["clarification_needed"] is True


async def test_inferential_questions_are_routed_to_the_reliability_pipeline(client):
    ds = await upload(client)
    body = await ask(client, ds, "Does orders significantly affect revenue?")
    assert body["route"] == "inferential" and body["execution"] is None


async def test_direct_plan_endpoint_validates_and_records_failures(client):
    ds = await upload(client)
    good = await client.post(f"/api/v1/datasets/{ds['id']}/queries", json={"plan": {"operation": "aggregate", "aggregation": "sum", "metric": "revenue"}})
    assert good.status_code == 201 and good.json()["status"] == "verified"
    bad = await client.post(f"/api/v1/datasets/{ds['id']}/queries", json={"plan": {"operation": "aggregate", "aggregation": "sum", "metric": "nope"}})
    assert bad.status_code == 201 and bad.json()["status"] == "unsupported"
    assert bad.json()["record"]["validation"]["plan_issues"][0]["code"] == "unknown_column"
    for evil in ({"operation": "shell", "metric": "x"}, {"operation": "aggregate", "aggregation": "sum", "metric": "revenue", "eval": "1+1"}):
        assert (await client.post(f"/api/v1/datasets/{ds['id']}/queries", json={"plan": evil})).status_code == 422


async def test_unknown_ids_and_validation_errors(client):
    missing = uuid.uuid4()
    assert (await client.post(f"/api/v1/datasets/{missing}/ask", json={"question": "total revenue"})).status_code == 404
    assert (await client.get(f"/api/v1/queries/{missing}")).status_code == 404
    assert (await client.get(f"/api/v1/queries/{missing}/graph")).status_code == 404
    assert (await client.post(f"/api/v1/queries/{missing}/rerun")).status_code == 404
    ds = await upload(client)
    assert (await client.post(f"/api/v1/datasets/{ds['id']}/ask", json={"question": "x"})).status_code == 422
    assert (await client.get("/api/v1/queries/not-a-uuid")).status_code == 422


async def test_deleting_a_dataset_deletes_its_executions(client):
    ds = await upload(client)
    ex = (await ask(client, ds, "total revenue"))["execution"]
    assert (await client.delete(f"/api/v1/datasets/{ds['id']}")).status_code == 204
    assert (await client.get(f"/api/v1/queries/{ex['id']}")).status_code == 404


async def test_llm_interpretation_path_is_used_and_recorded(client, llm):
    ds = await upload(client)
    llm.responses[:] = [{"status": "ok", "message": "", "plan": {"operation": "group_aggregate", "aggregation": "max", "metric": "revenue", "group_by": "channel"}}]
    body = await ask(client, ds, "biggest single sale per channel")
    rec = body["execution"]["record"]
    assert rec["interpreter"]["source"] == "llm" and body["execution"]["status"] == "verified"
    assert rec["result"]["extra"]["highest"] == {"group": "Search", "value": 300}


async def test_dirty_upload_still_answers_with_limitations(client):
    df = pd.concat([data.sales()] * 6, ignore_index=True)
    df["revenue"] = df["revenue"].astype(object)
    df.loc[0, "revenue"] = "oops"
    df.loc[1, "revenue"] = None
    ds = await upload(client, df)
    ex = (await ask(client, ds, "total revenue"))["execution"]
    assert ex["status"] == "verified_with_limitations"
    assert ex["record"]["accounting"]["excluded"] == {"missing_metric": 1, "invalid_metric": 1}


async def test_query_timeout_is_reported_not_hung(client, monkeypatch):
    import time

    from app.core.config import get_settings
    from app.services import query_service

    monkeypatch.setattr(get_settings(), "query_timeout_seconds", 0.05)
    monkeypatch.setattr(query_service, "run_pipeline", lambda *a, **k: time.sleep(0.5))
    ds = await upload(client)
    r = await client.post(f"/api/v1/datasets/{ds['id']}/ask", json={"question": "total revenue"})
    assert r.status_code == 504 and r.json()["error"]["code"] == "query_timeout"


async def test_where_and_why_returns_the_ranking_then_a_verified_comparison(client):
    import numpy as np

    r = np.random.default_rng(5)
    n = 500
    city = r.choice(["Alpha", "Beta", "Gamma", "Delta"], n)
    df = pd.DataFrame({"City": city, "Votes": r.poisson(30, n) + np.where(city == "Alpha", 50, 0), "Price range": np.clip(np.round(r.normal(2, 0.7, n) + np.where(city == "Alpha", 1.2, 0)), 1, 4)})
    ds = await upload(client, df, "places.csv")
    body = await ask(client, ds, "Where the price rage is maximum and why?")
    assert body["route"] == "query"
    first, why = body["execution"], body["followups"][0]
    assert first["status"] == "verified" and first["record"]["result"]["extra"]["highest"]["group"] == "Alpha"
    assert first["record"]["plan"]["min_group_size"] == 5
    assert why["status"] == "verified" and why["record"]["plan"]["operation"] == "compare_group" and why["record"]["plan"]["group_value"] == "Alpha"
    assert why["record"]["interpreter"]["of"] == first["id"]
    assert why["record"]["explanation"]["text"].startswith("In Alpha, Votes is higher")
    assert why["question"] == "Why is Price range highest in Alpha?"
    assert all(c["passed"] for c in why["record"]["validation"]["checks"])
    # a plain ranking has no follow-up
    plain = await ask(client, ds, "which city has the highest votes")
    assert plain["followups"] == []
