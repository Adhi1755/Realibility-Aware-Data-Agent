"""LLM_MODE=mock end to end: the whole workflow runs with no API key and no scripted fakes."""

import pytest

from app.services.mock_llm import MockLLMClient


@pytest.fixture
def llm():
    return MockLLMClient()


@pytest.fixture
def audit_llm():
    return MockLLMClient()


async def test_full_workflow_with_the_mock_llm(client, multi_csv):
    ds = (await client.post("/api/v1/datasets/upload", files={"file": ("d.csv", multi_csv, "text/csv")})).json()["id"]
    aid = (await client.post("/api/v1/analyses", json={"dataset_id": ds, "question": "Does advertising significantly affect sales?", "plan_now": False})).json()["id"]
    st = (await client.post(f"/api/v1/analyses/{aid}/run", json={"wait": True})).json()
    assert st["workflow_state"] == "completed", st

    analysis = (await client.get(f"/api/v1/analyses/{aid}")).json()
    assert analysis["llm_model"] == "mock-llm"
    assert analysis["plan"]["predictor_variables"] == ["advertising"] and analysis["plan"]["target_variable"] == "sales"
    report = (await client.get(f"/api/v1/analyses/{aid}/report")).json()
    assert report["headline"]["valid_runs"] == report["headline"]["total_runs"] > 0
    audits = (await client.get(f"/api/v1/analyses/{aid}/audits")).json()["items"]
    assert all(a["llm_model"] == "mock-llm" and "Mock" in a["llm_review"]["summary"] for a in audits)


async def test_readiness_reports_mock_mode_as_configured(client, storage, monkeypatch):
    from app.core.config import get_settings

    storage.upload_dir.mkdir(parents=True)
    monkeypatch.setattr(get_settings(), "llm_provider", "mock")
    assert (await client.get("/health/ready")).json()["llm_configured"] is True
