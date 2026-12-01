import uuid

CSV = ("text/csv")


async def _upload(client, name, data, ctype=CSV):
    return await client.post("/api/v1/datasets/upload", files={"file": (name, data, ctype)})


async def test_health(client):
    r = await client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok" and r.json()["database"] == "up"
    assert r.headers["X-Request-ID"]


async def test_upload_csv_creates_dataset_and_profile(client, sample_csv, storage):
    r = await _upload(client, "customers.csv", sample_csv)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["original_filename"] == "customers.csv"
    assert body["stored_filename"] != "customers.csv" and body["stored_filename"].endswith(".csv")
    assert (body["row_count"], body["column_count"]) == (6, 5)
    assert 0 < body["quality_score"] < 100
    assert (storage.upload_dir / body["stored_filename"]).exists()

    p = await client.get(f"/api/v1/datasets/{body['id']}/profile")
    assert p.status_code == 200
    prof = p.json()
    assert prof["duplicate_row_count"] == 1
    assert prof["missing_cell_count"] == 1
    types = {c["name"]: c["inferred_type"] for c in prof["columns"]}
    assert types == {
        "id": "numeric", "age": "numeric", "city": "categorical", "active": "boolean", "signup": "datetime",
    }
    age = next(c for c in prof["columns"] if c["name"] == "age")
    assert age["numeric"]["outlier_count"] == 2


async def test_upload_xlsx(client, sample_xlsx):
    r = await _upload(client, "book.xlsx", sample_xlsx, "application/octet-stream")
    assert r.status_code == 201
    assert r.json()["file_type"] == "xlsx"


async def test_upload_rejects_bad_extension(client):
    r = await _upload(client, "evil.exe", b"MZ")
    assert r.status_code == 415
    assert r.json()["error"]["code"] == "unsupported_file_type"


async def test_upload_rejects_empty_and_invalid(client, storage):
    assert (await _upload(client, "e.csv", b"")).status_code == 422
    r = await _upload(client, "h.csv", b"a,b\n")
    assert r.status_code == 422 and r.json()["error"]["code"] == "empty_dataset"
    r = await _upload(client, "fake.xlsx", b"not a workbook")
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_file"
    assert list(storage.upload_dir.iterdir()) == []  # nothing left behind


async def test_upload_too_large(client, storage):
    r = await _upload(client, "big.csv", b"a\n" + b"1\n" * storage.max_size_bytes)
    assert r.status_code == 413


async def test_upload_missing_file_field(client):
    r = await client.post("/api/v1/datasets/upload")
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"


async def test_list_get_and_pagination(client, sample_csv):
    ids = [(await _upload(client, f"d{i}.csv", sample_csv)).json()["id"] for i in range(3)]
    r = await client.get("/api/v1/datasets", params={"limit": 2})
    body = r.json()
    assert r.status_code == 200 and body["total"] == 3 and len(body["items"]) == 2
    r = await client.get("/api/v1/datasets", params={"limit": 2, "offset": 2})
    assert len(r.json()["items"]) == 1
    r = await client.get(f"/api/v1/datasets/{ids[0]}")
    assert r.status_code == 200 and r.json()["id"] == ids[0]
    assert (await client.get("/api/v1/datasets", params={"limit": 0})).status_code == 422


async def test_not_found_and_bad_uuid(client):
    missing = uuid.uuid4()
    for path in (f"/api/v1/datasets/{missing}", f"/api/v1/datasets/{missing}/profile"):
        r = await client.get(path)
        assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    assert (await client.delete(f"/api/v1/datasets/{missing}")).status_code == 404
    assert (await client.get("/api/v1/datasets/not-a-uuid")).status_code == 422


async def test_delete_removes_dataset_profile_and_file(client, sample_csv, storage):
    body = (await _upload(client, "d.csv", sample_csv)).json()
    r = await client.delete(f"/api/v1/datasets/{body['id']}")
    assert r.status_code == 204 and r.content == b""
    assert (await client.get(f"/api/v1/datasets/{body['id']}")).status_code == 404
    assert (await client.get(f"/api/v1/datasets/{body['id']}/profile")).status_code == 404
    assert not (storage.upload_dir / body["stored_filename"]).exists()


async def test_unhandled_error_returns_500_json(client, monkeypatch):
    from app.services import dataset_service

    def boom(*a, **k):
        raise RuntimeError("kaboom")

    monkeypatch.setattr(dataset_service, "profile_dataframe", boom)
    r = await _upload(client, "d.csv", b"a,b\n1,2\n")
    assert r.status_code == 500
    assert r.json()["error"]["code"] == "internal_error" and "kaboom" not in r.text


async def test_preview_returns_first_rows_for_csv_and_xlsx(client, sample_csv, sample_xlsx):
    body = (await client.post("/api/v1/datasets/upload", files={"file": ("d.csv", sample_csv, "text/csv")})).json()
    r = await client.get(f"/api/v1/datasets/{body['id']}/preview?rows=3")
    assert r.status_code == 200
    p = r.json()
    assert p["columns"] == ["id", "age", "city", "active", "signup"]
    assert p["shown_rows"] == 3 and p["total_rows"] == 6 and p["rows"][0][2] == "Paris"
    assert p["rows"][0][1] == "25.0" or p["rows"][0][1] == "25"
    x = (await client.post("/api/v1/datasets/upload", files={"file": ("d.xlsx", sample_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})).json()
    px = (await client.get(f"/api/v1/datasets/{x['id']}/preview")).json()
    assert px["columns"] == ["a", "b"] and px["rows"][3] == ["4", None]  # missing cell is null, not "nan"


async def test_preview_validates_and_handles_unknown_or_missing_file(client, sample_csv, storage):
    import uuid

    assert (await client.get(f"/api/v1/datasets/{uuid.uuid4()}/preview")).status_code == 404
    body = (await client.post("/api/v1/datasets/upload", files={"file": ("d.csv", sample_csv, "text/csv")})).json()
    assert (await client.get(f"/api/v1/datasets/{body['id']}/preview?rows=0")).status_code == 422
    assert (await client.get(f"/api/v1/datasets/{body['id']}/preview?rows=1000")).status_code == 422
    storage.path_for(body["stored_filename"]).unlink()
    assert (await client.get(f"/api/v1/datasets/{body['id']}/preview")).status_code == 404


async def test_dataset_with_a_running_workflow_cannot_be_deleted(client, session_factory, sample_csv):
    from app.models import AnalysisJob
    from app.schemas.workflow import WorkflowState

    up = await client.post("/api/v1/datasets/upload", files={"file": ("d.csv", sample_csv, "text/csv")})
    dataset_id = up.json()["id"]
    analysis = await client.post("/api/v1/analyses", json={"dataset_id": dataset_id, "question": "Does age affect id?", "plan_now": False})
    import uuid

    analysis_id = uuid.UUID(analysis.json()["id"])
    async with session_factory() as s:
        job = AnalysisJob(analysis_id=analysis_id, kind="run", state=WorkflowState.RUNNING_MULTIVERSE, config={})
        s.add(job)
        await s.commit()
        job_id = job.id

    blocked = await client.delete(f"/api/v1/datasets/{dataset_id}")
    assert blocked.status_code == 409 and "still running" in blocked.json()["error"]["message"]
    assert (await client.get(f"/api/v1/datasets/{dataset_id}")).status_code == 200  # nothing was removed

    async with session_factory() as s:
        (await s.get(AnalysisJob, job_id)).state = WorkflowState.COMPLETED
        await s.commit()
    assert (await client.delete(f"/api/v1/datasets/{dataset_id}")).status_code == 204
