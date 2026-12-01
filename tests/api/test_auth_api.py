"""Authentication and per-account isolation, through the real dependencies (no signed-in override)."""

import time

from app.core.security import create_access_token, decode_access_token, hash_password, verify_password

CSV = b"x,y\n1,2\n2,4\n3,6\n4,8\n5,11\n6,12\n"
SECRET = "test-signing-key-" + "x" * 32


async def _register(client, email="ada@example.com", password="correct horse", name="Ada"):
    r = await client.post("/api/v1/auth/register", json={"email": email, "password": password, "name": name})
    assert r.status_code == 201, r.text
    return r.json()


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _upload(client, token: str) -> str:
    r = await client.post("/api/v1/datasets/upload", files={"file": ("d.csv", CSV, "text/csv")}, headers=_auth(token))
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_password_hash_roundtrip_and_salting():
    a, b = hash_password("s3cret-pass"), hash_password("s3cret-pass")
    assert a != b and "s3cret-pass" not in a  # salted, never the plain text
    assert verify_password("s3cret-pass", a) and not verify_password("wrong", a)
    assert not verify_password("s3cret-pass", "not-a-hash")


def test_token_rejects_tampering_expiry_and_wrong_key():
    token = create_access_token("user-1", SECRET, ttl_seconds=60)
    assert decode_access_token(token, SECRET)["sub"] == "user-1"
    head, body, sig = token.split(".")
    for bad in (f"{head}.{body}.{sig[:-2]}AA", f"{head}.{body[:-2]}AA.{sig}", "garbage", ""):
        try:
            decode_access_token(bad, SECRET)
        except Exception as exc:
            assert type(exc).__name__ == "TokenError"
        else:
            raise AssertionError(f"accepted {bad!r}")
    for kwargs in ({"secret": "another-key"}, {"secret": SECRET, "now": time.time() + 120}):
        try:
            decode_access_token(token, **kwargs)
        except Exception as exc:
            assert type(exc).__name__ == "TokenError"
        else:
            raise AssertionError("accepted a token signed with another key or already expired")


async def test_data_routes_require_a_token(anon_client):
    for method, path in (
        ("get", "/api/v1/datasets"),
        ("get", "/api/v1/analyses"),
        ("get", "/api/v1/datasets/00000000-0000-0000-0000-000000000000"),
        ("get", "/api/v1/runs/00000000-0000-0000-0000-000000000000"),
        ("get", "/api/v1/queries/00000000-0000-0000-0000-000000000000"),
        ("get", "/api/v1/datasets/00000000-0000-0000-0000-000000000000/readiness"),
        ("get", "/api/v1/auth/me"),
    ):
        r = await getattr(anon_client, method)(path)
        assert r.status_code == 401, (path, r.status_code)
        assert r.json()["error"]["code"] == "unauthorized"
        assert r.headers["www-authenticate"] == "Bearer"
    r = await anon_client.post("/api/v1/datasets/upload", files={"file": ("d.csv", CSV, "text/csv")})
    assert r.status_code == 401
    r = await anon_client.get("/api/v1/datasets", headers=_auth("not.a.token"))
    assert r.status_code == 401
    assert (await anon_client.get("/health/live")).status_code == 200  # probes stay public


async def test_register_login_me(anon_client):
    out = await _register(anon_client, email="  Ada@Example.com ")
    assert out["user"]["email"] == "ada@example.com" and out["token_type"] == "bearer" and out["expires_in"] > 0
    assert "password" not in str(out).lower()
    me = await anon_client.get("/api/v1/auth/me", headers=_auth(out["access_token"]))
    assert me.status_code == 200 and me.json()["name"] == "Ada"

    r = await anon_client.post("/api/v1/auth/login", json={"email": "ADA@example.com", "password": "correct horse"})
    assert r.status_code == 200
    assert (await anon_client.get("/api/v1/datasets", headers=_auth(r.json()["access_token"]))).status_code == 200


async def test_register_validation_and_duplicates(anon_client):
    await _register(anon_client)
    dup = await anon_client.post("/api/v1/auth/register", json={"email": "ADA@example.com", "password": "another pass"})
    assert dup.status_code == 409
    for body in ({"email": "nope", "password": "long enough"}, {"email": "a@b.co", "password": "short"}):
        assert (await anon_client.post("/api/v1/auth/register", json=body)).status_code == 422


async def test_wrong_password_and_unknown_email_look_the_same(anon_client):
    await _register(anon_client)
    wrong = await anon_client.post("/api/v1/auth/login", json={"email": "ada@example.com", "password": "nope nope"})
    unknown = await anon_client.post("/api/v1/auth/login", json={"email": "nobody@example.com", "password": "nope nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["error"]["message"] == unknown.json()["error"]["message"]


async def test_failed_logins_are_throttled(anon_client):
    await _register(anon_client)
    creds = {"email": "ada@example.com", "password": "wrong password"}
    for _ in range(3):  # the test throttle allows 3 failures per minute
        assert (await anon_client.post("/api/v1/auth/login", json=creds)).status_code == 401
    blocked = await anon_client.post("/api/v1/auth/login", json={**creds, "password": "correct horse"})
    assert blocked.status_code == 429 and blocked.json()["error"]["code"] == "too_many_requests"


async def test_accounts_cannot_see_each_others_data(anon_client):
    ada = (await _register(anon_client))["access_token"]
    bob = (await _register(anon_client, email="bob@example.com", name="Bob"))["access_token"]
    dataset_id = await _upload(anon_client, ada)

    ask = await anon_client.post(f"/api/v1/datasets/{dataset_id}/queries", headers=_auth(ada),
                                 json={"plan": {"operation": "aggregate", "metric": "y", "aggregation": "sum"}, "question": "total y"})
    assert ask.status_code == 201, ask.text
    execution_id = ask.json()["id"]
    analysis = await anon_client.post("/api/v1/analyses", headers=_auth(ada), json={"dataset_id": dataset_id, "question": "Does x affect y?", "plan_now": False})
    assert analysis.status_code == 201, analysis.text
    analysis_id = analysis.json()["id"]

    assert [d["id"] for d in (await anon_client.get("/api/v1/datasets", headers=_auth(ada))).json()["items"]] == [dataset_id]
    assert (await anon_client.get("/api/v1/datasets", headers=_auth(bob))).json() == {"items": [], "total": 0, "limit": 50, "offset": 0}
    assert (await anon_client.get("/api/v1/analyses", headers=_auth(bob))).json()["total"] == 0
    assert (await anon_client.get("/api/v1/analyses", headers=_auth(ada))).json()["total"] == 1

    for path in (
        f"/api/v1/datasets/{dataset_id}",
        f"/api/v1/datasets/{dataset_id}/profile",
        f"/api/v1/datasets/{dataset_id}/preview",
        f"/api/v1/datasets/{dataset_id}/analyses",
        f"/api/v1/datasets/{dataset_id}/queries",
        f"/api/v1/datasets/{dataset_id}/readiness",
        f"/api/v1/datasets/{dataset_id}/readiness/rows",
        f"/api/v1/queries/{execution_id}",
        f"/api/v1/queries/{execution_id}/graph",
        f"/api/v1/analyses/{analysis_id}",
        f"/api/v1/analyses/{analysis_id}/status",
        f"/api/v1/analyses/{analysis_id}/runs",
        f"/api/v1/analyses/{analysis_id}/provenance",
    ):
        assert (await anon_client.get(path, headers=_auth(bob))).status_code == 404, path
        assert (await anon_client.get(path, headers=_auth(ada))).status_code == 200, path

    # Writes and ids passed in a body are refused the same way.
    assert (await anon_client.post("/api/v1/analyses", headers=_auth(bob), json={"dataset_id": dataset_id, "question": "Does x affect y?"})).status_code == 404
    assert (await anon_client.post(f"/api/v1/datasets/{dataset_id}/ask", headers=_auth(bob), json={"question": "total y"})).status_code == 404
    assert (await anon_client.post(f"/api/v1/analyses/{analysis_id}/run", headers=_auth(bob), json={})).status_code == 404
    assert (await anon_client.post(f"/api/v1/queries/{execution_id}/rerun", headers=_auth(bob))).status_code == 404
    bobs = await _upload(anon_client, bob)
    cross = await anon_client.post(f"/api/v1/queries/{execution_id}/rerun", headers=_auth(ada), json={"against_dataset_id": bobs})
    assert cross.status_code == 404
    assert (await anon_client.delete(f"/api/v1/datasets/{dataset_id}", headers=_auth(bob))).status_code == 404
    assert (await anon_client.get(f"/api/v1/datasets/{dataset_id}", headers=_auth(ada))).status_code == 200  # still there


async def test_first_account_adopts_datasets_uploaded_before_accounts_existed(anon_client, session_factory):
    from app.models import Dataset

    async with session_factory() as s:
        legacy = Dataset(original_filename="old.csv", stored_filename="old-file.csv", file_type="csv", file_size_bytes=1, row_count=1, column_count=1)
        s.add(legacy)
        await s.commit()
        legacy_id = str(legacy.id)

    first = (await _register(anon_client))["access_token"]
    second = (await _register(anon_client, email="bob@example.com"))["access_token"]
    assert [d["id"] for d in (await anon_client.get("/api/v1/datasets", headers=_auth(first))).json()["items"]] == [legacy_id]
    assert (await anon_client.get("/api/v1/datasets", headers=_auth(second))).json()["total"] == 0


async def test_registrations_from_one_client_are_throttled(anon_client):
    for i in range(3):  # the test throttle allows 3 attempts per minute
        await _register(anon_client, email=f"user{i}@example.com")
    blocked = await anon_client.post("/api/v1/auth/register", json={"email": "user3@example.com", "password": "another pass"})
    assert blocked.status_code == 429 and blocked.json()["error"]["code"] == "too_many_requests"
