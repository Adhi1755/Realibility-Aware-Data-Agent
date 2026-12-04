from __future__ import annotations

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


GOOGLE_ONLY_HASH = "!google"  # not a scrypt hash, so verify_password() is always False for it


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A local account. `email` is stored lower-cased; `password_hash` is a salted scrypt hash, never the password."""

    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(254), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    # Google account id ("sub" claim). Set for accounts created with, or linked to, Google sign-in. Such accounts that
    # never chose a password carry the unusable hash GOOGLE_ONLY_HASH.
    google_sub: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
