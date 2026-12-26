"""Environment-based MongoDB and JWT configuration."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path

from dotenv import load_dotenv

from database.errors import MongoConfigurationError

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class MongoSettings:
    """MongoDB Atlas connection and JWT settings."""

    uri: str
    database: str
    jwt_secret: str
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60


def _environment_value(name: str) -> str:
    return os.getenv(name, "").strip()


def get_mongo_settings() -> MongoSettings | None:
    """Return Mongo/JWT settings, or None for explicit local CSV mode."""
    load_dotenv(PROJECT_ROOT / ".env", override=False)
    uri = _environment_value("MONGODB_URI")
    database = _environment_value("MONGODB_DB") or "marketpulse"
    jwt_secret = _environment_value("JWT_SECRET_KEY")
    if not uri and not jwt_secret:
        return None
    if not uri:
        raise MongoConfigurationError(
            "Set MONGODB_URI when JWT_SECRET_KEY is configured."
        )
    if not jwt_secret:
        raise MongoConfigurationError(
            "Set JWT_SECRET_KEY when MONGODB_URI is configured."
        )
    if not uri.startswith(("mongodb://", "mongodb+srv://")):
        raise MongoConfigurationError(
            "MONGODB_URI must start with mongodb:// or mongodb+srv://."
        )
    if len(jwt_secret) < 32:
        raise MongoConfigurationError(
            "JWT_SECRET_KEY must contain at least 32 characters."
        )
    if not database or any(character in database for character in "/\\ ."):
        raise MongoConfigurationError(
            "MONGODB_DB must be a valid MongoDB database name."
        )
    try:
        expire_minutes = int(
            _environment_value("JWT_EXPIRE_MINUTES") or "60"
        )
    except ValueError as error:
        raise MongoConfigurationError(
            "JWT_EXPIRE_MINUTES must be a whole number."
        ) from error
    if expire_minutes < 1 or expire_minutes > 1440:
        raise MongoConfigurationError(
            "JWT_EXPIRE_MINUTES must be between 1 and 1440."
        )
    algorithm = _environment_value("JWT_ALGORITHM") or "HS256"
    if algorithm != "HS256":
        raise MongoConfigurationError(
            "Only the HS256 JWT algorithm is supported."
        )
    return MongoSettings(
        uri=uri,
        database=database,
        jwt_secret=jwt_secret,
        jwt_algorithm=algorithm,
        jwt_expire_minutes=expire_minutes,
    )


def get_api_url() -> str:
    """Return the FastAPI base URL for the Streamlit frontend."""
    return (
        _environment_value("MARKETPULSE_API_URL")
        or "http://127.0.0.1:8000"
    ).rstrip("/")
