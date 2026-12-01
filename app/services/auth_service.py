"""Local accounts: registration, sign-in with throttling, and token -> user resolution."""

from __future__ import annotations

import time
import uuid
from collections import defaultdict, deque

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, TooManyRequestsError, UnauthorizedError
from app.core.logging import get_logger
from app.core.security import TokenError, create_access_token, decode_access_token, hash_password, verify_password
from app.models import Dataset, User
from app.schemas.auth import RegisterRequest, TokenResponse, UserRead

logger = get_logger(__name__)

_BAD_CREDENTIALS = "Incorrect email or password."
# Verified against when the email is unknown, so a miss costs the same time as a wrong password.
_DUMMY_HASH = hash_password("rada-timing-equaliser")


class LoginThrottle:
    """Sliding-window limit on FAILED sign-ins per key (client + email). In-process, like the job dispatchers."""

    def __init__(self, max_attempts: int, window_seconds: float) -> None:
        self.max_attempts = max_attempts
        self.window = window_seconds
        self._failures: dict[str, deque[float]] = defaultdict(deque)

    def _prune(self, key: str, now: float) -> deque[float]:
        q = self._failures[key]
        while q and now - q[0] >= self.window:
            q.popleft()
        if not q:
            self._failures.pop(key, None)
        return q

    def check(self, key: str) -> None:
        now = time.monotonic()
        q = self._prune(key, now)
        if len(q) >= self.max_attempts:
            wait = int(self.window - (now - q[0])) + 1
            raise TooManyRequestsError(f"Too many failed sign-in attempts. Try again in about {wait} seconds.")

    def failed(self, key: str) -> None:
        self._failures[key].append(time.monotonic())

    def succeeded(self, key: str) -> None:
        self._failures.pop(key, None)


class AuthService:
    def __init__(self, session: AsyncSession, secret: str, token_ttl_seconds: int, throttle: LoginThrottle) -> None:
        self.session = session
        self.secret = secret
        self.ttl = token_ttl_seconds
        self.throttle = throttle

    def _token_response(self, user: User) -> TokenResponse:
        return TokenResponse(
            access_token=create_access_token(str(user.id), self.secret, self.ttl),
            expires_in=self.ttl,
            user=UserRead.model_validate(user),
        )

    async def register(self, payload: RegisterRequest, client: str = "unknown") -> TokenResponse:
        key = f"register|{client}"
        self.throttle.check(key)  # every attempt counts, so one client cannot mass-create accounts
        self.throttle.failed(key)
        if await self.session.scalar(select(User.id).where(User.email == payload.email)):
            raise ConflictError("An account with this email already exists. Sign in instead.")
        is_first = (await self.session.scalar(select(func.count()).select_from(User)) or 0) == 0
        user = User(
            email=payload.email,
            name=payload.name.strip() or payload.email.split("@")[0],
            password_hash=hash_password(payload.password),
        )
        self.session.add(user)
        try:
            await self.session.flush()
            if is_first:  # datasets uploaded before accounts existed belong to the first account
                await self.session.execute(update(Dataset).where(Dataset.owner_id.is_(None)).values(owner_id=user.id))
            await self.session.commit()
        except IntegrityError:
            await self.session.rollback()
            raise ConflictError("An account with this email already exists. Sign in instead.") from None
        logger.info("user_registered", extra={"user_id": str(user.id)})
        return self._token_response(user)

    async def login(self, email: str, password: str, client: str) -> TokenResponse:
        key = f"{client}|{email}"
        self.throttle.check(key)
        user = await self.session.scalar(select(User).where(User.email == email))
        ok = verify_password(password, user.password_hash if user else _DUMMY_HASH)
        if user is None or not ok:
            self.throttle.failed(key)
            raise UnauthorizedError(_BAD_CREDENTIALS)
        self.throttle.succeeded(key)
        return self._token_response(user)

    async def user_from_token(self, token: str) -> User:
        try:
            claims = decode_access_token(token, self.secret)
            user_id = uuid.UUID(claims["sub"])
        except (TokenError, ValueError):
            raise UnauthorizedError("Your session is invalid or has expired. Sign in again.") from None
        user = await self.session.get(User, user_id)
        if user is None:
            raise UnauthorizedError("Your session is invalid or has expired. Sign in again.")
        return user
