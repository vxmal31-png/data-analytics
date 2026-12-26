"""Create or promote the first Admin account from environment variables."""

from __future__ import annotations

import os

from pymongo import MongoClient

from database.auth import hash_password, validate_credentials
from database.config import get_mongo_settings
from database.errors import AuthenticationError, MongoConfigurationError
from database.mongo_repository import MongoRepository


def main() -> None:
    settings = get_mongo_settings()
    if settings is None:
        raise MongoConfigurationError(
            "Configure MONGODB_URI and JWT_SECRET_KEY first."
        )
    email = os.getenv("MARKETPULSE_ADMIN_EMAIL", "").strip()
    password = os.getenv("MARKETPULSE_ADMIN_PASSWORD", "")
    try:
        email, password = validate_credentials(email, password)
    except AuthenticationError as error:
        raise MongoConfigurationError(str(error)) from error

    client = MongoClient(settings.uri)
    try:
        repository = MongoRepository(client[settings.database])
        repository.upsert_admin(email, hash_password(password))
    finally:
        client.close()


if __name__ == "__main__":
    main()
