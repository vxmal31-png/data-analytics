"""MongoDB repository for users, sales, reports and revoked JWTs."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from hashlib import sha256
from typing import Any

from bson import ObjectId
from pymongo.database import Database
from pymongo.errors import (
    BulkWriteError,
    ConfigurationError,
    DuplicateKeyError,
    PyMongoError,
)

from database.errors import MongoOperationError


class MongoRepository:
    """Small MongoDB repository with indexes and explicit error handling."""

    def __init__(self, database: Database) -> None:
        self._database = database
        self.users = database["users"]
        self.sales = database["sales"]
        self.reports = database["reports"]
        self.revoked_tokens = database["revoked_tokens"]
        self.ensure_indexes()

    def ensure_indexes(self) -> None:
        try:
            self.users.create_index("email", unique=True)
            self.sales.create_index("source_row_key", unique=True)
            self.sales.create_index([("Date", 1)])
            self.reports.create_index([("created_by", 1), ("created_at", -1)])
            self.revoked_tokens.create_index("token_hash", unique=True)
            self.revoked_tokens.create_index(
                "expires_at",
                expireAfterSeconds=0,
            )
        except (ConfigurationError, PyMongoError) as error:
            raise MongoOperationError(
                "Could not initialize MongoDB indexes."
            ) from error

    @staticmethod
    def _execute(operation: Any) -> Any:
        try:
            return operation()
        except (ConfigurationError, PyMongoError) as error:
            raise MongoOperationError(
                "The MongoDB request failed. Check the URI, network access, "
                "database user and cluster status."
            ) from error

    def create_user(
        self,
        email: str,
        password_hash: str,
        role: str = "staff",
    ) -> dict[str, Any]:
        if role not in {"admin", "staff"}:
            raise ValueError("role must be admin or staff.")
        document = {
            "email": email,
            "password_hash": password_hash,
            "role": role,
            "is_active": True,
            "created_at": datetime.now(timezone.utc),
        }
        try:
            result = self.users.insert_one(document)
        except DuplicateKeyError as error:
            raise MongoOperationError(
                "A user with this email already exists."
            ) from error
        except (ConfigurationError, PyMongoError) as error:
            raise MongoOperationError(
                "Could not create the user."
            ) from error
        document["_id"] = result.inserted_id
        return document

    def find_user_by_email(self, email: str) -> dict[str, Any] | None:
        return self._execute(
            lambda: self.users.find_one({"email": email.lower()})
        )

    def find_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        try:
            object_id = ObjectId(user_id)
        except (TypeError, ValueError):
            return None
        return self._execute(
            lambda: self.users.find_one({"_id": object_id})
        )

    def upsert_admin(
        self,
        email: str,
        password_hash: str,
    ) -> dict[str, Any]:
        """Create or promote the bootstrap administrator."""
        try:
            result = self.users.find_one_and_update(
                {"email": email.lower()},
                {
                    "$set": {
                        "password_hash": password_hash,
                        "role": "admin",
                        "is_active": True,
                    },
                    "$setOnInsert": {
                        "created_at": datetime.now(timezone.utc),
                    },
                },
                upsert=True,
                return_document=True,
            )
        except (ConfigurationError, PyMongoError) as error:
            raise MongoOperationError(
                "Could not create the bootstrap administrator."
            ) from error
        return result

    def fetch_sales_data(self) -> list[dict[str, Any]]:
        try:
            documents = list(
                self.sales.find(
                    {},
                    {"_id": 0, "source_row_key": 0, "imported_by": 0,
                     "imported_at": 0},
                ).sort("Date", 1)
            )
        except (ConfigurationError, PyMongoError) as error:
            raise MongoOperationError(
                "Could not load sales records."
            ) from error
        return documents

    def import_sales_rows(
        self,
        rows: Sequence[Mapping[str, Any]],
    ) -> int:
        if not rows:
            return 0
        documents = []
        now = datetime.now(timezone.utc)
        for row in rows:
            document = dict(row)
            document["imported_at"] = now
            documents.append(document)
        try:
            result = self.sales.insert_many(documents, ordered=False)
        except BulkWriteError as error:
            details = error.details or {}
            return int(details.get("nInserted", 0))
        except (ConfigurationError, PyMongoError) as error:
            raise MongoOperationError(
                "Could not import sales rows."
            ) from error
        return len(result.inserted_ids)

    def save_business_report(
        self,
        user_id: str,
        report_type: str,
        filters: Mapping[str, Any],
        payload: Mapping[str, Any],
    ) -> dict[str, Any]:
        document = {
            "created_by": user_id,
            "report_type": report_type,
            "filters": dict(filters),
            "payload": dict(payload),
            "created_at": datetime.now(timezone.utc),
        }
        try:
            result = self.reports.insert_one(document)
        except (ConfigurationError, PyMongoError) as error:
            raise MongoOperationError(
                "Could not save the report."
            ) from error
        document["_id"] = result.inserted_id
        document["id"] = str(result.inserted_id)
        document.pop("_id", None)
        return document

    def list_business_reports(
        self,
        user_id: str,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        if limit < 1:
            raise ValueError("limit must be greater than zero.")
        try:
            documents = list(
                self.reports.find(
                    {"created_by": user_id},
                    {"payload": 0},
                ).sort("created_at", -1).limit(limit)
            )
        except (ConfigurationError, PyMongoError) as error:
            raise MongoOperationError(
                "Could not load report history."
            ) from error
        for document in documents:
            document["id"] = str(document.pop("_id"))
        return documents

    def revoke_token(
        self,
        token: str,
        expires_at: datetime,
    ) -> None:
        token_hash = sha256(token.encode("utf-8")).hexdigest()
        try:
            self.revoked_tokens.update_one(
                {"token_hash": token_hash},
                {
                    "$set": {
                        "token_hash": token_hash,
                        "expires_at": expires_at,
                    }
                },
                upsert=True,
            )
        except (ConfigurationError, PyMongoError) as error:
            raise MongoOperationError(
                "Could not revoke the session."
            ) from error

    def is_token_revoked(self, token: str) -> bool:
        token_hash = sha256(token.encode("utf-8")).hexdigest()
        try:
            return self.revoked_tokens.find_one(
                {"token_hash": token_hash}
            ) is not None
        except (ConfigurationError, PyMongoError) as error:
            raise MongoOperationError(
                "Could not validate the session."
            ) from error
