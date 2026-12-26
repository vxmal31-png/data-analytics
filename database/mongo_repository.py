"""MongoDB repository for users, sales, reports and revoked JWTs."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from hashlib import sha256
from re import escape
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
            self.sales.create_index([("Branch", 1), ("Date", 1)])
            self.sales.create_index([("Product Line", 1), ("Date", 1)])
            self.sales.create_index([("Payment Method", 1), ("Date", 1)])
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

    @staticmethod
    def _sales_query(
        filters: Mapping[str, Any] | None = None,
        search: str | None = None,
    ) -> dict[str, Any]:
        query: dict[str, Any] = {}
        filters = filters or {}
        start_date = filters.get("start_date")
        end_date = filters.get("end_date")
        if start_date or end_date:
            date_query: dict[str, str] = {}
            if start_date:
                date_query["$gte"] = str(start_date)
            if end_date:
                date_query["$lte"] = str(end_date)
            query["Date"] = date_query
        for field, key in (
            ("Branch", "branch"),
            ("Product Line", "category"),
            ("Payment Method", "payment_method"),
        ):
            value = filters.get(key)
            if value:
                query[field] = str(value)
        if search:
            escaped = str(search).strip()
            if escaped:
                escaped = escape(escaped)
                query["$or"] = [
                    {"Invoice ID": {"$regex": escaped, "$options": "i"}},
                    {"Branch": {"$regex": escaped, "$options": "i"}},
                    {"Product Line": {"$regex": escaped, "$options": "i"}},
                    {"Payment Method": {"$regex": escaped, "$options": "i"}},
                ]
        return query

    def fetch_sales_data(
        self,
        filters: Mapping[str, Any] | None = None,
        search: str | None = None,
    ) -> list[dict[str, Any]]:
        try:
            documents = list(
                self.sales.find(
                    self._sales_query(filters, search),
                    {"_id": 0, "source_row_key": 0, "imported_by": 0,
                     "imported_at": 0},
                ).sort("Date", 1)
            )
        except (ConfigurationError, PyMongoError) as error:
            raise MongoOperationError(
                "Could not load sales records."
            ) from error
        return documents

    def fetch_sales_page(
        self,
        filters: Mapping[str, Any] | None = None,
        search: str | None = None,
        page: int = 1,
        page_size: int = 25,
        sort_by: str = "Date",
        sort_direction: int = 1,
    ) -> tuple[list[dict[str, Any]], int]:
        if page < 1 or page_size < 1:
            raise ValueError("page and page_size must be greater than zero.")
        allowed_sort_fields = {
            "Date",
            "Invoice ID",
            "Branch",
            "Product Line",
            "Payment Method",
            "Total",
            "Quantity",
        }
        sort_field = sort_by if sort_by in allowed_sort_fields else "Date"
        query = self._sales_query(filters, search)
        try:
            total = self.sales.count_documents(query)
            documents = list(
                self.sales.find(
                    query,
                    {"_id": 0, "source_row_key": 0, "imported_by": 0,
                     "imported_at": 0},
                )
                .sort(sort_field, sort_direction)
                .skip((page - 1) * page_size)
                .limit(page_size)
            )
        except (ConfigurationError, PyMongoError) as error:
            raise MongoOperationError(
                "Could not load paginated sales records."
            ) from error
        return documents, total

    def fetch_sales_options(self) -> dict[str, list[str]]:
        try:
            return {
                "branches": sorted(
                    value for value in self.sales.distinct("Branch") if value
                ),
                "categories": sorted(
                    value for value in self.sales.distinct("Product Line") if value
                ),
                "payment_methods": sorted(
                    value for value in self.sales.distinct("Payment Method") if value
                ),
            }
        except (ConfigurationError, PyMongoError) as error:
            raise MongoOperationError(
                "Could not load sales filter options."
            ) from error

    def find_sale_by_invoice(self, invoice_id: str) -> dict[str, Any] | None:
        try:
            document = self.sales.find_one(
                {"Invoice ID": invoice_id},
                {"_id": 0, "source_row_key": 0, "imported_by": 0,
                 "imported_at": 0},
            )
        except (ConfigurationError, PyMongoError) as error:
            raise MongoOperationError(
                "Could not load the requested sale."
            ) from error
        return document

    def find_existing_source_keys(
        self,
        source_keys: Sequence[str],
    ) -> set[str]:
        if not source_keys:
            return set()
        try:
            documents = self.sales.find(
                {"source_row_key": {"$in": list(source_keys)}},
                {"source_row_key": 1, "_id": 0},
            )
            return {
                str(document["source_row_key"])
                for document in documents
                if document.get("source_row_key")
            }
        except (ConfigurationError, PyMongoError) as error:
            raise MongoOperationError(
                "Could not check existing sales duplicates."
            ) from error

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

    def change_password(
        self,
        user_id: str,
        password_hash: str,
    ) -> bool:
        try:
            object_id = ObjectId(user_id)
        except (TypeError, ValueError):
            return False
        try:
            result = self.users.update_one(
                {"_id": object_id, "is_active": True},
                {"$set": {"password_hash": password_hash}},
            )
        except (ConfigurationError, PyMongoError) as error:
            raise MongoOperationError(
                "Could not update the account password."
            ) from error
        return result.matched_count == 1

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
