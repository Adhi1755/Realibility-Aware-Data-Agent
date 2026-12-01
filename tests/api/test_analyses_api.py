import uuid

import httpx

from app.core.exceptions import LLMError
from app.services.llm import AnthropicLLMClient
from tests.fakes import plan_dict

QUESTION = "Does advertising expenditure significantly affect sales?"


async def _dataset(client, data) -> str:
    r = await client.post("/api/v1/datasets/upload", files={"file": ("ads.csv", data, "text/csv")})
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def _analyze(client, dataset_id, question=QUESTION):
    return await client.post("/api/v1/analyses", json={"dataset_id": dataset_id, "question": question})


async def test_successful_regression_analysis(client, ads_csv, llm):
    ds = await _dataset(client, ads_csv)
    r = await _analyze(client, ds)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "completed" and body["dataset_id"] == ds
    assert body["llm_model"] == "fake-model" and body["error_code"] is None
    assert body["plan"]["method"] == "simple_linear_regression"
    res = body["result"]
    assert res["significant"] is True and res["direction"] == "positive"
    assert 2.0 < res["effect_estimate"] < 3.0
    assert res["p_value"] < 0.001 and res["sample_size"] == 60
    assert res["confidence_interval"]["lower"] < res["effect_estimate"] < res["confidence_interval"]["upper"]
    assert res["primary_predictor"] == "advertising"
    assert len(llm.calls) == 1

    got = await client.get(f"/api/v1/analyses/{body['id']}")
    # SQLite drops tzinfo on timestamps, so compare everything else.
    skip = {"created_at", "updated_at"}
    assert got.status_code == 200
    assert {k: v for k, v in got.json().items() if k not in skip} == {k: v for k, v in body.items() if k not in skip}


async def test_correlation_and_multiple_regression(client, ads_csv, llm):
    ds = await _dataset(client, ads_csv)
    llm.responses = [plan_dict(analysis_type="correlation", method="spearman_correlation")]
    r = await _analyze(client, ds)
    assert r.status_code == 201 and r.json()["result"]["effect_measure"] == "spearman_rho"

    llm.responses = [plan_dict(method="multiple_linear_regression", covariates=["region"])]
    r = await _analyze(client, ds)
    assert r.status_code == 201
    assert [c["term"] for c in r.json()["result"]["coefficients"]] == ["const", "advertising", "region=s"]


async def test_list_dataset_analyses(client, ads_csv):
    ds = await _dataset(client, ads_csv)
    ids = [(await _analyze(client, ds)).json()["id"] for _ in range(3)]
    r = await client.get(f"/api/v1/datasets/{ds}/analyses", params={"limit": 2})
    body = r.json()
    assert r.status_code == 200 and body["total"] == 3 and len(body["items"]) == 2
    assert {i["id"] for i in body["items"]} <= set(ids)
    other = await _dataset(client, ads_csv)
    assert (await client.get(f"/api/v1/datasets/{other}/analyses")).json()["total"] == 0


async def test_unknown_dataset_and_analysis_404(client):
    missing = str(uuid.uuid4())
    r = await _analyze(client, missing)
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    assert (await client.get(f"/api/v1/analyses/{missing}")).status_code == 404
    assert (await client.get(f"/api/v1/datasets/{missing}/analyses")).status_code == 404
    assert (await client.get("/api/v1/analyses/not-a-uuid")).status_code == 422


async def test_request_validation(client, ads_csv):
    ds = await _dataset(client, ads_csv)
    assert (await _analyze(client, ds, "hi")).status_code == 422
    assert (await client.post("/api/v1/analyses", json={"question": QUESTION})).status_code == 422


async def test_invalid_column_returns_422_and_persists_failed_analysis(client, ads_csv, llm):
    ds = await _dataset(client, ads_csv)
    llm.responses = [plan_dict(predictor_variables=["adspend"])]
    r = await _analyze(client, ds)
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "invalid_analysis_plan" and err["details"][0]["code"] == "unknown_column"
    assert len(llm.calls) == 2  # one repair attempt

    stored = (await client.get(f"/api/v1/analyses/{err['analysis_id']}")).json()
    assert stored["status"] == "failed" and stored["error_code"] == "invalid_analysis_plan"
    assert stored["result"] is None and stored["plan"] is None


async def test_incompatible_method_rejected(client, ads_csv, llm):
    ds = await _dataset(client, ads_csv)
    llm.responses = [plan_dict(target_variable="region")]
    r = await _analyze(client, ds)
    assert r.status_code == 422 and r.json()["error"]["details"][0]["code"] == "type_mismatch"


async def test_llm_unsupported_method_returns_502(client, ads_csv, llm):
    ds = await _dataset(client, ads_csv)
    llm.responses = [plan_dict(method="random_forest")]
    r = await _analyze(client, ds)
    assert r.status_code == 502 and r.json()["error"]["code"] == "llm_error"


async def test_llm_outage_returns_502_and_marks_failed(client, ads_csv, llm):
    ds = await _dataset(client, ads_csv)
    llm.responses = [LLMError("The language model request failed.")]
    r = await _analyze(client, ds)
    assert r.status_code == 502
    stored = (await client.get(f"/api/v1/analyses/{r.json()['error']['analysis_id']}")).json()
    assert stored["status"] == "failed" and stored["error_code"] == "llm_error"


async def test_execution_failure_keeps_plan(client, llm):
    ds = await _dataset(client, b"advertising,sales\n1,2\n2,4\n3,5\n")
    r = await _analyze(client, ds)
    assert r.status_code == 422 and r.json()["error"]["code"] == "analysis_execution_failed"
    stored = (await client.get(f"/api/v1/analyses/{r.json()['error']['analysis_id']}")).json()
    assert stored["status"] == "failed" and stored["plan"]["method"] == "simple_linear_regression"


async def test_missing_api_key_returns_503(session_factory, storage, ads_csv, client):
    from app.api.deps import get_llm_client

    client._transport.app.dependency_overrides[get_llm_client] = lambda: AnthropicLLMClient(None, "m")
    ds = await _dataset(client, ads_csv)
    r = await _analyze(client, ds)
    assert r.status_code == 503 and r.json()["error"]["code"] == "llm_not_configured"
