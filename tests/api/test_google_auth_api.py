"""Sign in with Google: claim checks and the account create / link / reuse rules (Google itself is faked)."""

import pytest

from app.api.deps import get_google_verifier
from app.core.exceptions import UnauthorizedError
from app.services.google_identity import GoogleIdentity, identity_from_claims

CLIENT = "client-123.apps.googleusercontent.com"
CRED = "x" * 40


def _claims(**over):
    base = {"aud": CLIENT, "iss": "https://accounts.google.com", "sub": "g-1", "email": "Ada@Example.com", "email_verified": "true", "name": "Ada L"}
    return {**base, **over}


def test_valid_claims_become_an_identity():
    i = identity_from_claims(_claims(), CLIENT)
    assert i == GoogleIdentity(sub="g-1", email="ada@example.com", name="Ada L")


@pytest.mark.parametrize("bad", [{"aud": "someone-else"}, {"iss": "https://evil.example"}, {"email_verified": "false"}, {"sub": ""}, {"email": "nope"}])
def test_bad_claims_are_rejected(bad):
    with pytest.raises(UnauthorizedError):
        identity_from_claims(_claims(**bad), CLIENT)


def _fake(app, identity=None, error=None):
    async def verify(credential):
        if error:
            raise error
        return identity

    app.dependency_overrides[get_google_verifier] = lambda: verify


async def test_first_google_sign_in_creates_an_account(app, anon_client):
    _fake(app, GoogleIdentity("g-1", "ada@example.com", "Ada L"))
    r = await anon_client.post("/api/v1/auth/google", json={"credential": CRED})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["user"]["email"] == "ada@example.com" and body["user"]["name"] == "Ada L"
    me = await anon_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200 and me.json()["email"] == "ada@example.com"
    # the same Google account signs in again as the same user
    again = await anon_client.post("/api/v1/auth/google", json={"credential": CRED})
    assert again.json()["user"]["id"] == body["user"]["id"]


async def test_google_account_cannot_sign_in_with_a_password(app, anon_client):
    _fake(app, GoogleIdentity("g-1", "ada@example.com", "Ada L"))
    await anon_client.post("/api/v1/auth/google", json={"credential": CRED})
    r = await anon_client.post("/api/v1/auth/login", json={"email": "ada@example.com", "password": "anything at all"})
    assert r.status_code == 401


async def test_google_links_to_an_existing_password_account(app, anon_client):
    reg = await anon_client.post("/api/v1/auth/register", json={"email": "ada@example.com", "password": "correct horse", "name": "Ada"})
    _fake(app, GoogleIdentity("g-9", "ada@example.com", "Ada L"))
    r = await anon_client.post("/api/v1/auth/google", json={"credential": CRED})
    assert r.status_code == 200 and r.json()["user"]["id"] == reg.json()["user"]["id"]
    ok = await anon_client.post("/api/v1/auth/login", json={"email": "ada@example.com", "password": "correct horse"})
    assert ok.status_code == 200  # the password still works


async def test_rejected_google_token_is_401(app, anon_client):
    _fake(app, error=UnauthorizedError("Google sign-in failed."))
    r = await anon_client.post("/api/v1/auth/google", json={"credential": CRED})
    assert r.status_code == 401


async def test_auth_config_reports_the_client_id(app, anon_client, monkeypatch):
    from app.core.config import get_settings

    r = await anon_client.get("/api/v1/auth/config")
    assert r.status_code == 200 and "google_client_id" in r.json()
    monkeypatch.setattr(get_settings(), "google_client_id", CLIENT)
    assert (await anon_client.get("/api/v1/auth/config")).json()["google_client_id"] == CLIENT
