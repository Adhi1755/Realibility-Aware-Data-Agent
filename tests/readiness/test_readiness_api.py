"""End-to-end through the HTTP API: upload → recommend → preview → apply → validate → undo/reset → analysis."""

import hashlib

import pandas as pd
import pytest

pytestmark = pytest.mark.asyncio

MESSY = (
    "Customer_ID,Sales,Price,Joined,Active,City,Rating\n"
    "00125,1200,\"₹1,200\",2026-01-15,Yes,Bengaluru,4\n"
    "00126,1500,\"₹1,500\",2026-01-16,No,Bangalore,5\n"
    "00127,unknown,\"₹900\",2026-01-17,Yes,bangalore,3\n"
    "00128,1800,\"₹2,000\",2026-01-18,No, Bengaluru ,4\n"
    "00128,1800,\"₹2,000\",2026-01-18,No, Bengaluru ,4\n"
    "00130,2000,\"₹1,100\",2026-01-19,Yes,Chennai,5\n"
).encode()


async def upload(client, content: bytes = MESSY, name: str = "messy.csv"):
    r = await client.post("/api/v1/datasets/upload", files={"file": (name, content, "text/csv")})
    assert r.status_code == 201, r.text
    return r.json()


def base(ds):
    return f"/api/v1/datasets/{ds['id']}/readiness"


async def readiness(client, ds, **params):
    r = await client.get(base(ds), params=params)
    assert r.status_code == 200, r.text
    return r.json()


def col(report, name):
    return next(c for c in report["columns"] if c["name"] == name)


async def test_report_overview_and_recommendations(client):
    ds = await upload(client)
    rep = await readiness(client, ds)
    ov = rep["overview"]
    assert (ov["rows"], ov["columns"], ov["duplicate_rows"], ov["file_type"]) == (6, 7, 1, "csv")
    assert ov["columns_with_type_mismatch"] >= 3 and ov["transformations_applied"] == 0 and ov["quality_score"] is not None
    assert rep["readiness"]["status"] == "needs_review" and rep["readiness"]["task"] is None
    sales, price, joined = col(rep, "Sales"), col(rep, "Price"), col(rep, "Joined")
    assert sales["recommendation"]["kind"] == "convert_numeric" and sales["recommendation"]["confidence"] == "medium"
    assert sales["recommendation"]["stats"]["marker_values"] == 1 and sales["counts"]["marker"] == 1
    assert price["recommendation"]["confidence"] == "medium" and joined["recommendation"]["confidence"] == "high"
    assert col(rep, "Customer_ID")["semantic_type"] == "identifier"
    # raw "00125" was already turned into 125 by the typed loader: restoring the text is offered as safe
    cid = col(rep, "Customer_ID")["recommendation"]
    assert cid["kind"] == "convert_text" and cid["safe_to_bulk_apply"] and cid["confidence"] == "high"
    assert any(i["code"] == "duplicate_rows" for i in rep["issues"])


async def test_preview_never_changes_data(client):
    ds = await upload(client)
    r = await client.post(f"{base(ds)}/transformations/preview", json={"spec": {"kind": "convert_numeric", "column": "Sales"}})
    assert r.status_code == 200
    p = r.json()
    assert not p["can_apply"] and p["failed"] == 1 and p["converted"] == 5 and p["rows_before"] == p["rows_after"] == 6
    assert {row["status"] for row in p["sample"]} >= {"requires_handling", "valid_conversion"}
    assert (await readiness(client, ds))["overview"]["transformations_applied"] == 0


async def test_failed_conversion_is_blocked_then_applied_with_explicit_approval_and_values_are_correct(client):
    ds = await upload(client)
    blocked = await client.post(f"{base(ds)}/transformations", json={"spec": {"kind": "convert_numeric", "column": "Sales"}})
    assert blocked.status_code == 422 and blocked.json()["error"]["code"] == "transformation_blocked"
    no_approval = await client.post(f"{base(ds)}/transformations", json={"spec": {"kind": "convert_numeric", "column": "Sales", "failed_policy": "to_missing"}})
    assert no_approval.status_code == 422 and "approval" in no_approval.json()["error"]["message"]
    ok = await client.post(f"{base(ds)}/transformations", json={"spec": {"kind": "convert_numeric", "column": "Sales", "failed_policy": "to_missing", "approved_failed_as_missing": True}})
    assert ok.status_code == 201
    body = ok.json()
    assert body["transformation"]["report"]["failed"] == 1 and body["transformation"]["report"]["new_missing"] == 1 and body["transformation"]["sequence"] == 1
    rep = body["report"]
    assert col(rep, "Sales")["status"] == "converted" and col(rep, "Sales")["current_label"] == "Decimal number" and col(rep, "Sales")["recommendation"] is None
    assert col(rep, "Sales")["missing_count"] == 1 and rep["overview"]["missing_cells"] == 1  # the converted-to-missing value is visible in the working data
    rows = (await client.get(f"{base(ds)}/rows", params={"view": "working"})).json()
    i = rows["columns"].index("Sales")
    assert [r[i] for r in rows["rows"]] == ["1200", "1500", None, "1800", "1800", "2000"]
    orig = (await client.get(f"{base(ds)}/rows", params={"view": "original"})).json()
    assert [r[i] for r in orig["rows"]][2] == "unknown" and orig["flags"][2][i] == "marker"


async def test_stored_profile_and_quality_follow_the_working_dataset(client):
    ds = await upload(client)
    before = (await client.get(f"/api/v1/datasets/{ds['id']}/profile")).json()
    assert next(c for c in before["columns"] if c["name"] == "Sales")["inferred_type"] == "categorical"
    await client.post(f"{base(ds)}/transformations", json={"spec": {"kind": "convert_numeric", "column": "Sales", "failed_policy": "to_missing", "approved_failed_as_missing": True}})
    after = (await client.get(f"/api/v1/datasets/{ds['id']}/profile")).json()
    s = next(c for c in after["columns"] if c["name"] == "Sales")
    assert s["inferred_type"] == "numeric" and s["numeric"]["max"] == 2000 and s["missing_count"] == 1
    await client.post(f"{base(ds)}/transformations", json={"spec": {"kind": "drop_duplicates", "approved": True}})
    assert (await client.get(f"/api/v1/datasets/{ds['id']}")).json()["row_count"] == 5


async def test_original_file_is_never_modified_and_reset_restores_it(client, storage):
    ds = await upload(client)
    path = storage.path_for(ds["stored_filename"])
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert digest == ds["content_sha256"]
    await client.post(f"{base(ds)}/transformations", json={"spec": {"kind": "convert_text", "column": "Customer_ID"}})
    await client.post(f"{base(ds)}/transformations", json={"spec": {"kind": "drop_duplicates", "approved": True}})
    assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
    rep = (await client.post(f"{base(ds)}/reset")).json()
    assert rep["overview"]["rows"] == 6 and rep["overview"]["transformations_applied"] == 0 and rep["working_fingerprint"] is None
    assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
    hist = (await client.get(f"{base(ds)}/history")).json()
    assert [h["status"] for h in hist] == ["undone", "undone"]  # audit trail kept
    assert (await client.get(f"/api/v1/datasets/{ds['id']}")).json()["row_count"] == 6


async def test_undo_restores_previous_state_and_recomputes(client):
    ds = await upload(client)
    await client.post(f"{base(ds)}/transformations", json={"spec": {"kind": "convert_text", "column": "Customer_ID"}})
    r2 = await client.post(f"{base(ds)}/transformations", json={"spec": {"kind": "drop_duplicates", "approved": True}})
    assert r2.json()["report"]["overview"]["rows"] == 5
    rep = (await client.post(f"{base(ds)}/transformations/undo")).json()
    assert rep["overview"]["rows"] == 6 and rep["overview"]["transformations_applied"] == 1
    assert col(rep, "Customer_ID")["status"] == "converted"
    rep = (await client.post(f"{base(ds)}/transformations/undo")).json()
    assert rep["overview"]["transformations_applied"] == 0
    assert (await client.post(f"{base(ds)}/transformations/undo")).status_code == 404


async def test_leading_zeros_restored_exactly(client):
    ds = await upload(client)
    await client.post(f"{base(ds)}/transformations", json={"spec": {"kind": "convert_text", "column": "Customer_ID"}})
    rows = (await client.get(f"{base(ds)}/rows")).json()
    i = rows["columns"].index("Customer_ID")
    assert [r[i] for r in rows["rows"]][:3] == ["00125", "00126", "00127"]


async def test_apply_safe_applies_only_high_confidence_lossless_changes(client):
    ds = await upload(client)
    res = (await client.post(f"{base(ds)}/transformations/apply-safe")).json()
    applied = {a["columns"][0] for a in res["applied"]}
    assert applied == {"Customer_ID", "Joined"} and all(a["source"] == "bulk_safe" for a in res["applied"])
    skipped = {s["column"] for s in res["skipped"]}
    assert {"Sales", "Price", "Active"} <= skipped  # medium confidence / failed values: left for review
    assert col(res["report"], "Sales")["recommendation"] is not None
    assert col(res["report"], "Joined")["current_label"] == "Date / time"


async def test_decisions_ignore_and_keep_original(client):
    ds = await upload(client)
    rep = (await client.post(f"{base(ds)}/decisions", json={"column": "Sales", "decision": "ignore"})).json()
    assert col(rep, "Sales")["status"] == "ignored"
    rep = (await client.post(f"{base(ds)}/decisions", json={"column": "Sales", "decision": "keep_original"})).json()
    assert col(rep, "Sales")["status"] == "kept_original"
    ign = rep["readiness"]["checks"]
    assert not any(c["code"] == "type_mismatch" and c["column"] == "Sales" for c in ign)
    rep = (await client.post(f"{base(ds)}/decisions", json={"column": "Sales", "decision": "clear"})).json()
    assert col(rep, "Sales")["status"] == "needs_action"
    assert (await client.post(f"{base(ds)}/decisions", json={"column": "Nope", "decision": "ignore"})).status_code == 422


async def test_inspect_duplicates_and_outliers_and_rows_paging(client):
    ds = await upload(client)
    d = (await client.get(f"{base(ds)}/inspect", params={"kind": "duplicates"})).json()
    assert d["total_flagged"] == 2 and d["row_numbers"] == [4, 5]
    o = (await client.get(f"{base(ds)}/inspect", params={"kind": "outliers", "column": "Rating"})).json()
    assert o["method"] == "iqr" and o["total_flagged"] == 0
    assert (await client.get(f"{base(ds)}/inspect", params={"kind": "outliers", "column": "City"})).status_code == 422
    p = (await client.get(f"{base(ds)}/rows", params={"page": 2, "page_size": 4})).json()
    assert p["total_rows"] == 6 and len(p["rows"]) == 2 and p["page"] == 2


async def test_invalid_requests_are_rejected_with_actionable_errors(client):
    ds = await upload(client)
    bad = [{"kind": "run_python", "column": "x"}, {"kind": "convert_numeric", "column": "Sales", "extra": 1}, {"kind": "convert_datetime", "column": "Joined", "format": "%x"},
           {"kind": "convert_numeric"}, {"kind": "convert_boolean", "column": "Active", "mapping": {"yes": True, "no": True}},
           {"kind": "impute", "column": "City", "method": "mean"}, {"kind": "convert_numeric", "column": "NoSuchColumn"}]
    for spec in bad:
        r = await client.post(f"{base(ds)}/transformations", json={"spec": spec})
        assert r.status_code == 422, (spec, r.text)
    import uuid

    assert (await client.get(f"/api/v1/datasets/{uuid.uuid4()}/readiness")).status_code == 404
    assert (await client.get(f"{base(ds)}/rows", params={"page": 0})).status_code == 422
    assert (await client.get(f"{base(ds)}", params={"task_type": "nonsense"})).status_code == 422
    assert (await client.post(f"{base(ds)}/transformations", json={"spec": {"kind": "drop_duplicates"}})).status_code == 422  # approval missing


async def test_markers_and_categories_via_api(client):
    ds = await upload(client, b"seg,city\nGold,Bengaluru\nunknown,Bangalore\nSilver,bangalore\nGold,Bengaluru\nunknown,Chennai\nSilver,Chennai\n")
    rep = await readiness(client, ds)
    seg = col(rep, "seg")["recommendation"]
    assert seg["kind"] == "set_missing_markers" and seg["confidence"] == "low"
    r = await client.post(f"{base(ds)}/transformations", json={"spec": {"kind": "set_missing_markers", "column": "seg", "markers": ["unknown"]}})
    assert r.status_code == 201 and col(r.json()["report"], "seg")["missing_count"] == 2  # the two 'unknown' markers are now genuinely missing
    cities = col(rep, "city")["recommendation"]
    assert cities["kind"] == "normalize_categories"
    r = await client.post(f"{base(ds)}/transformations", json={"spec": {"kind": "normalize_categories", "column": "city", "mapping": {"bangalore": "Bangalore"}}})
    assert r.status_code == 201


async def test_task_specific_readiness_blocks_text_target_then_passes_after_conversion(client):
    data = b"sales,ad\n\"$1,200\",5\n\"$1,500\",6\n\"$900\",7\n\"$2,000\",9\n\"$1,100\",4\n\"$1,300\",8\n\"$1,000\",5\n\"$1,700\",8\n\"$1,250\",6\n\"$1,400\",7\n"
    ds = await upload(client, data)
    rep = await readiness(client, ds, task_type="regression", target="sales", predictors=["ad"])
    assert rep["readiness"]["status"] == "blocked"
    assert any(c["code"] == "needs_numeric_conversion" for c in rep["readiness"]["checks"])
    ok = await client.post(f"{base(ds)}/transformations", json={"spec": {"kind": "convert_numeric", "column": "sales"}})
    assert ok.status_code == 201
    rep = await readiness(client, ds, task_type="regression", target="sales", predictors=["ad"])
    assert rep["readiness"]["status"] in ("passed", "needs_review") and not any(c["level"] == "blocking" for c in rep["readiness"]["checks"])


async def test_duplicate_column_names_and_malformed_and_empty_files(client):
    ds = await upload(client, b"a,a,b\n1,2,3\n4,5,6\n", "dup.csv")
    rep = await readiness(client, ds)
    assert any(i["code"] == "duplicate_column_names" for i in rep["issues"]) and rep["readiness"]["status"] == "needs_review"
    for payload in (b"", b"\x00\x01\x02garbage", b"a,b\n"):
        r = await client.post("/api/v1/datasets/upload", files={"file": ("bad.csv", payload, "text/csv")})
        assert r.status_code == 422


async def test_xlsx_dataset_is_supported(client):
    import io

    df = pd.DataFrame({"id": ["007", "008"], "amount": ["1,200", "1,500"], "n": [1, 2]})
    buf = io.BytesIO()
    df.to_excel(buf, index=False)
    r = await client.post("/api/v1/datasets/upload", files={"file": ("d.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    ds = r.json()
    rep = await readiness(client, ds)
    assert rep["overview"]["file_type"] == "xlsx" and col(rep, "id")["samples"][0] == "007"
    assert col(rep, "amount")["recommendation"]["kind"] == "convert_numeric"


async def test_analysis_uses_the_working_dataset_and_records_its_version(client, llm):
    rows = "\n".join(f"\"${1000 + 37 * i + (i % 5) * 11}\",{5 + (i % 9)}" for i in range(40))
    ds = await upload(client, f"sales,advertising\n{rows}\n".encode(), "sales.csv")
    # before conversion the target is text: the existing planner validation refuses the analysis (no misleading result)
    a = await client.post("/api/v1/analyses", json={"dataset_id": ds["id"], "question": "Does advertising affect sales?"})
    assert a.status_code == 422
    await client.post(f"{base(ds)}/transformations", json={"spec": {"kind": "convert_numeric", "column": "sales"}})
    a = await client.post("/api/v1/analyses", json={"dataset_id": ds["id"], "question": "Does advertising affect sales?"})
    assert a.status_code == 201, a.text
    result = a.json()["result"]
    assert result["sample_size"] == 40 and result["target_variable"] == "sales"
    wd = (await client.get(f"/api/v1/datasets/{ds['id']}")).json()
    assert wd["row_count"] == 40


async def test_research_record_documents_detection_decisions_and_before_after(client):
    ds = await upload(client)
    await client.post(f"{base(ds)}/transformations", json={"spec": {"kind": "convert_datetime", "column": "Joined", "format": "%Y-%m-%d"}})
    await client.post(f"{base(ds)}/transformations", json={"spec": {"kind": "convert_numeric", "column": "Sales", "failed_policy": "to_missing", "approved_failed_as_missing": True}})
    await client.post(f"{base(ds)}/decisions", json={"column": "Active", "decision": "keep_original"})
    rec = (await client.get(f"{base(ds)}/research-record")).json()
    by = {r["column"]: r for r in rec["recommendations"]}
    assert by["Joined"]["decision"] == "accepted" and by["Sales"]["decision"] == "accepted_modified" and by["Active"]["decision"] == "rejected" and by["Price"]["decision"] == "pending"
    conv = {c["column"]: c for c in rec["conversions"]}
    assert conv["Sales"]["converted"] == 5 and conv["Sales"]["failed"] == 1 and conv["Sales"]["success_rate"] == pytest.approx(5 / 6, abs=1e-3)
    assert rec["original_sha256"] == ds["content_sha256"] and rec["working_fingerprint"]
    assert {c["name"] for c in rec["original_columns"]} == {c["name"] for c in rec["final_columns"]}
    assert rec["quality_before"]["rows"] == rec["quality_after"]["rows"] == 6


async def test_deleting_a_dataset_deletes_its_history(client):
    ds = await upload(client)
    await client.post(f"{base(ds)}/transformations", json={"spec": {"kind": "convert_text", "column": "Customer_ID"}})
    assert (await client.delete(f"/api/v1/datasets/{ds['id']}")).status_code == 204
    assert (await client.get(f"{base(ds)}/history")).status_code == 404


async def test_large_dataset_profile_and_conversion_stay_fast(client):
    import time

    import numpy as np

    n = 25_000
    rng = np.random.default_rng(1)
    df = pd.DataFrame({"amount": [f"₹{v:,.2f}" for v in rng.gamma(2, 50, n)], "day": pd.date_range("2020-01-01", periods=n, freq="h").strftime("%Y-%m-%d"), "g": rng.choice(["a", "b", "c"], n)})
    ds = await upload(client, df.to_csv(index=False).encode(), "big.csv")
    t0 = time.perf_counter()
    rep = await readiness(client, ds)
    t_profile = time.perf_counter() - t0
    assert rep["overview"]["rows"] == n and col(rep, "amount")["recommendation"]["kind"] == "convert_numeric"
    t0 = time.perf_counter()
    r = await client.post(f"{base(ds)}/transformations", json={"spec": {"kind": "convert_numeric", "column": "amount"}})
    t_apply = time.perf_counter() - t0
    assert r.status_code == 201 and t_profile < 15 and t_apply < 20


async def test_analysis_gate_blocks_when_task_cannot_run_and_explains(client, llm):
    from tests.fakes import plan_dict

    llm.responses[:] = [plan_dict(predictor_variables=["advertising"], covariates=["a", "b"], method="multiple_linear_regression")]
    ds = await upload(client, b"sales,advertising,a,b\n10,1,3,5\n12,2,1,4\n15,3,9,2\n19,4,2,8\n", "tiny.csv")
    r = await client.post("/api/v1/analyses", json={"dataset_id": ds["id"], "question": "Does advertising affect sales?"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "data_not_ready"
    assert "complete row" in r.json()["error"]["message"] and r.json()["error"]["details"][0]["code"] == "insufficient_rows"
