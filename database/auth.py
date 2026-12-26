"""Password hashing and JWT helpers."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import bcrypt
import jwt

from database.errors import AuthenticationError

MINIMUM_PASSWORD_LENGTH = 12


def validate_credentials(email: str, password: str) -> tuple[str, str]:
    normalized_email = email.strip().lower()
    if not normalized_email or "@" not in normalized_email:
        raise AuthenticationError("Enter a valid email address.")
    if len(password) < MINIMUM_PASSWORD_LENGTH:
        raise AuthenticationError(
            f"Use a password with at least {MINIMUM_PASSWORD_LENGTH} characters."
        )
    return normalized_email, password


def hash_password(password: str) -> str:
    return bcrypt.hashpw(
        password.encode("utf-8"),
        bcrypt.gensalt(rounds=12),
    ).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(
            password.encode("utf-8"),
            password_hash.encode("utf-8"),
        )
    except (TypeError, ValueError):
        return False


def create_access_token(
    user_id: str,
    email: str,
    role: str,
    secret: str,
    algorithm: str,
    expire_minutes: int,
) -> tuple[str, str]:
    now = datetime.now(timezone.utc)
    token_id = uuid4().hex
    payload = {
        "sub": user_id,
        "email": email,
        "role": role,
        "jti": token_id,
        "iat": now,
        "exp": now + timedelta(minutes=expire_minutes),
    }
    return jwt.encode(payload, secret, algorithm=algorithm), token_id


def decode_access_token(
    token: str,
    secret: str,
    algorithm: str,
) -> dict[str, object]:
    try:
        return jwt.decode(
            token,
            secret,
            algorithms=[algorithm],
            options={"require": ["sub", "email", "role", "jti", "exp"]},
        )
    except jwt.PyJWTError as error:
        raise AuthenticationError(
            "Your session is invalid or has expired. Please login again."
        ) from error
