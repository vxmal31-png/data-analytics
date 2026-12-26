"""Opt-in live MongoDB Atlas verification."""

import os
from pathlib import Path
import unittest

from fastapi.testclient import TestClient
from pymongo import MongoClient

from backend.api import create_app
from database.auth import hash_password
from database.mongo_repository import MongoRepository

LIVE_VARIABLES = (
    "MONGODB_TEST_URI",
    "MONGODB_TEST_DB",
    "MARKETPULSE_TEST_CSV_PATH",
    "MARKETPULSE_TEST_JWT_SECRET",
)


@unittest.skipUnless(
    all(os.getenv(name) for name in LIVE_VARIABLES),
    "Set MongoDB Atlas test URI, database, real CSV path and JWT secret.",
)
class MongoLiveIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = MongoClient(os.environ["MONGODB_TEST_URI"])
        cls.database = cls.client[os.environ["MONGODB_TEST_DB"]]
        cls.repository = MongoRepository(cls.database)
        cls.api = create_app(
            repository=cls.repository,
            jwt_secret=os.environ["MARKETPULSE_TEST_JWT_SECRET"],
        )
        cls.http = TestClient(cls.api)
        cls.csv_path = Path(os.environ["MARKETPULSE_TEST_CSV_PATH"])
        if not cls.csv_path.is_file():
            raise unittest.SkipTest("The configured live CSV path is missing.")

    @classmethod
    def tearDownClass(cls):
        cls.database.drop_collection("users")
        cls.database.drop_collection("sales")
        cls.database.drop_collection("reports")
        cls.database.drop_collection("revoked_tokens")
        cls.client.close()

    def test_live_atlas_auth_import_duplicate_and_report(self):
        self.repository.create_user(
            "marketpulse-live-admin@example.com",
            hash_password("live-admin-password-123"),
            role="admin",
        )
        login = self.http.post(
            "/auth/login",
            json={
                "email": "marketpulse-live-admin@example.com",
                "password": "live-admin-password-123",
            },
        )
        self.assertEqual(login.status_code, 200)
        token = login.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        csv_content = self.csv_path.read_bytes()
        first = self.http.post(
            "/sales/import",
            headers=headers,
            files={"file": ("sales.csv", csv_content, "text/csv")},
        )
        self.assertEqual(first.status_code, 200)
        self.assertGreater(first.json()["newly_imported_details"], 0)

        duplicate = self.http.post(
            "/sales/import",
            headers=headers,
            files={"file": ("sales.csv", csv_content, "text/csv")},
        )
        self.assertEqual(duplicate.status_code, 200)
        self.assertEqual(duplicate.json()["newly_imported_details"], 0)

        sales = self.http.get("/sales", headers=headers)
        self.assertEqual(sales.status_code, 200)
        self.assertGreater(len(sales.json()["sales"]), 0)

        report = self.http.post(
            "/reports",
            headers=headers,
            json={
                "report_type": "Live Atlas report",
                "filters": {"source": "live-test"},
                "payload": {"summary": {"row_count": len(sales.json()["sales"])}},
            },
        )
        self.assertEqual(report.status_code, 201)
        history = self.http.get("/reports", headers=headers)
        self.assertEqual(history.status_code, 200)
        self.assertGreater(len(history.json()["reports"]), 0)

        logout = self.http.post("/auth/logout", headers=headers)
        self.assertEqual(logout.status_code, 200)


if __name__ == "__main__":
    unittest.main()
