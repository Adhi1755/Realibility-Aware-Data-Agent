"""Password hashing and signed access tokens, standard library only.

* Passwords: scrypt with a random 16-byte salt, stored as ``scrypt$n$r$p$salt$hash`` (base64url).
* Tokens: compact HS256 JWTs (``header.payload.signature``) with ``sub``, ``iat`` and ``exp`` claims.
  Verification is constant-time and rejects any other algorithm, so a token cannot downgrade itself.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import secrets
import time
from pathlib import Path

_SCRYPT_N, _SCRYPT_R, _SCRYPT_P = 2**14, 8, 1
_SALT_BYTES, _KEY_BYTES = 16, 32
_HEADER = {"alg": "HS256", "typ": "JWT"}


class TokenError(Exception):
    """The token is malformed, tampered with, signed with another key, or expired."""


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


# ----------------------------------------------------------------------------- passwords
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(_SALT_BYTES)
    key = hashlib.scrypt(password.encode(), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=_KEY_BYTES)
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${_b64(salt)}${_b64(key)}"


def verify_password(password: str, stored: str) -> bool:
    """False for a wrong password and for anything that is not a hash this module produced."""
    try:
        scheme, n, r, p, salt, expected = stored.split("$")
        if scheme != "scrypt":
            return False
        expected_key = _unb64(expected)
        key = hashlib.scrypt(
            password.encode(), salt=_unb64(salt), n=int(n), r=int(r), p=int(p), dklen=len(expected_key)
        )
    except (ValueError, TypeError, binascii.Error):
        return False
    return hmac.compare_digest(key, expected_key)


# ----------------------------------------------------------------------------- tokens
def _sign(signing_input: bytes, secret: str) -> str:
    return _b64(hmac.new(secret.encode(), signing_input, hashlib.sha256).digest())


def create_access_token(subject: str, secret: str, ttl_seconds: float, now: float | None = None) -> str:
    issued = int(now if now is not None else time.time())
    payload = {"sub": subject, "iat": issued, "exp": issued + int(ttl_seconds)}
    head = _b64(json.dumps(_HEADER, separators=(",", ":")).encode())
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    return f"{head}.{body}.{_sign(f'{head}.{body}'.encode(), secret)}"


def decode_access_token(token: str, secret: str, now: float | None = None) -> dict:
    """Return the claims of a valid, unexpired token or raise ``TokenError``."""
    try:
        head, body, sig = token.split(".")
    except (ValueError, AttributeError):
        raise TokenError("Malformed token.") from None
    if not hmac.compare_digest(_sign(f"{head}.{body}".encode(), secret), sig):
        raise TokenError("Invalid token signature.")
    try:
        header = json.loads(_unb64(head))
        claims = json.loads(_unb64(body))
    except (ValueError, binascii.Error):
        raise TokenError("Malformed token.") from None
    if not isinstance(header, dict) or header.get("alg") != "HS256" or not isinstance(claims, dict):
        raise TokenError("Unsupported token.")
    exp = claims.get("exp")
    if not isinstance(exp, (int, float)) or (now if now is not None else time.time()) >= exp:
        raise TokenError("Token expired.")
    if not isinstance(claims.get("sub"), str) or not claims["sub"]:
        raise TokenError("Token has no subject.")
    return claims


def load_or_create_dev_secret(path: Path) -> str:
    """Development only: a signing key persisted next to the uploads so tokens survive reloads (file mode 0600)."""
    try:
        existing = path.read_text().strip()
        if len(existing) >= 32:
            return existing
    except OSError:
        pass
    secret = secrets.token_urlsafe(48)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(secret)
    path.chmod(0o600)
    return secret
