"""Verify a Google ID token (the `credential` from Google Identity Services) and return who it belongs to.

The token is checked by Google's own `tokeninfo` endpoint, which validates the signature and expiry; we then check the
claims that matter for us: it was issued to OUR client id, by Google, for a verified email address.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import httpx

from app.core.exceptions import ServiceUnavailableError, UnauthorizedError
from app.core.logging import get_logger

logger = get_logger(__name__)

TOKENINFO_URL = "https://oauth2.googleapis.com/tokeninfo"
_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}
_INVALID = "Google sign-in failed. Try again, or use your email and password."


@dataclass(frozen=True)
class GoogleIdentity:
    sub: str
    email: str
    name: str


GoogleVerifier = Callable[[str], Awaitable[GoogleIdentity]]


def identity_from_claims(claims: dict, client_id: str) -> GoogleIdentity:
    """Pure claim checks (kept separate from the network call so they can be tested exhaustively)."""
    if claims.get("aud") != client_id:
        raise UnauthorizedError(_INVALID)  # a token issued to some other app must never sign anyone in here
    if claims.get("iss") not in _ISSUERS:
        raise UnauthorizedError(_INVALID)
    if str(claims.get("email_verified")).lower() != "true":
        raise UnauthorizedError("Your Google email address is not verified.")
    sub, email = claims.get("sub"), claims.get("email")
    if not isinstance(sub, str) or not sub or not isinstance(email, str) or "@" not in email:
        raise UnauthorizedError(_INVALID)
    name = claims.get("name") if isinstance(claims.get("name"), str) else ""
    return GoogleIdentity(sub=sub, email=email.strip().lower(), name=name.strip() or email.split("@")[0])


def make_google_verifier(client_id: str | None, timeout: float = 10.0) -> GoogleVerifier:
    async def verify(credential: str) -> GoogleIdentity:
        if not client_id:
            raise ServiceUnavailableError("Sign in with Google is not configured on this server.")
        try:
            async with httpx.AsyncClient(timeout=timeout) as http:
                response = await http.get(TOKENINFO_URL, params={"id_token": credential})
        except httpx.HTTPError as exc:
            logger.warning("google_tokeninfo_unreachable", extra={"error_type": type(exc).__name__})
            raise ServiceUnavailableError("Could not reach Google to verify your sign-in. Try again shortly.") from exc
        if response.status_code != 200:
            raise UnauthorizedError(_INVALID)
        return identity_from_claims(response.json(), client_id)

    return verify
