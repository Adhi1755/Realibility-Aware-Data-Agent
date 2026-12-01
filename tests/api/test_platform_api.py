import os

from app.api.deps import get_file_storage


async def test_liveness_and_health(client):
    assert (await client.get("/health/live")).json() == {"status": "alive"}
    h = await client.get("/health")
    assert h.status_code == 200 and h.json()["database"] == "up"


async def test_readiness_checks_database_and_storage(client, storage):
    r = await client.get("/health/ready")
    assert r.status_code == 503 and r.json()["status"] == "not_ready" and r.json()["checks"]["storage"] == "unavailable"
    storage.upload_dir.mkdir(parents=True)
    r = await client.get("/health/ready")
    body = r.json()
    assert r.status_code == 200 and body["status"] == "ready"
    assert body["checks"] == {"database": "up", "storage": "writable"} and body["llm_configured"] is False and body["api_version"] == "v1"


async def test_readiness_fails_when_database_is_down(client, storage):
    from app.db.session import get_db

    async def broken():
        class S:
            async def execute(self, *_):
                raise RuntimeError("db down")
        yield S()

    storage.upload_dir.mkdir(parents=True)
    client._transport.app.dependency_overrides[get_db] = broken
    r = await client.get("/health/ready")
    assert r.status_code == 503 and r.json()["checks"]["database"] == "down"
    assert (await client.get("/health")).status_code == 503


async def test_cors_for_the_frontend_origin(client):
    r = await client.options(
        "/api/v1/analyses", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"}
    )
    assert r.status_code == 200 and r.headers["access-control-allow-origin"] == "http://localhost:3000"
    r = await client.get("/health/live", headers={"Origin": "http://localhost:3000"})
    assert r.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert "X-Request-ID" in r.headers["access-control-expose-headers"]
    r = await client.get("/health/live", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in r.headers


async def test_error_responses_also_carry_cors_headers(client):
    r = await client.get("/api/v1/datasets/00000000-0000-0000-0000-000000000000", headers={"Origin": "http://localhost:3000"})
    assert r.status_code == 404 and r.headers["access-control-allow-origin"] == "http://localhost:3000"


async def test_openapi_documents_the_whole_api(client):
    spec = (await client.get("/openapi.json")).json()
    paths = spec["paths"]
    expected = [
        ("post", "/api/v1/datasets/upload"), ("get", "/api/v1/analyses"), ("post", "/api/v1/analyses"),
        ("post", "/api/v1/analyses/{analysis_id}/run"), ("post", "/api/v1/analyses/{analysis_id}/rerun"),
        ("post", "/api/v1/analyses/{analysis_id}/cancel"), ("get", "/api/v1/analyses/{analysis_id}/status"),
        ("get", "/api/v1/analyses/{analysis_id}/report"), ("get", "/api/v1/analyses/{analysis_id}/provenance"),
        ("get", "/api/v1/analyses/{analysis_id}/jobs"), ("get", "/api/v1/analyses/{analysis_id}/runs"),
        ("post", "/api/v1/analyses/{analysis_id}/audit"), ("get", "/api/v1/analyses/{analysis_id}/reliability"),
        ("get", "/api/v1/analyses/{analysis_id}/sensitivity"), ("get", "/api/v1/analyses/{analysis_id}/specification-curve"),
        ("get", "/api/v1/runs/{run_id}"), ("get", "/health/ready"),
    ]  # fmt: skip
    for method, path in expected:
        assert method in paths[path], (method, path)
    ids = [op["operationId"] for p in paths.values() for op in p.values()]
    assert len(ids) == len(set(ids)) and "workflow_run_workflow" in ids and "reports_get_report" in ids
    assert {t["name"] for t in spec["tags"]} >= {"workflow", "reports", "datasets", "analyses", "runs", "health"}
    assert "FinalReport" in spec["components"]["schemas"] and "WorkflowStatusRead" in spec["components"]["schemas"]
    assert "reliability" in spec["info"]["description"].lower()
