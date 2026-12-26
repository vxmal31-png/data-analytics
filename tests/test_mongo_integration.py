import os
import unittest
from unittest.mock import patch

import mongomock
from fastapi.testclient import TestClient

from backend.api import create_app
from database.auth import create_access_token, hash_password
from database.config import get_mongo_settings
from database.csv_import import import_sales_csv
from database.errors import (
    CSVImportError,
    MongoConfigurationError,
)
from database.mongo_repository import MongoRepository


class MongoConfigurationTests(unittest.TestCase):
    def test_local_mode_is_returned_when_configuration_is_absent(self):
        with patch.dict(os.environ, {}, clear=True), patch(
            "database.config.load_dotenv"
        ):
            self.assertIsNone(get_mongo_settings())

    def test_partial_configuration_is_reported(self):
        with patch.dict(
            os.environ,
            {"MONGODB_URI": "mongodb://localhost:27017"},
            clear=True,
        ), patch("database.config.load_dotenv"):
            with self.assertRaises(MongoConfigurationError):
                get_mongo_settings()


class MongoAPIIntegrationTests(unittest.TestCase):
    def setUp(self):
        database = mongomock.MongoClient()["marketpulse_test"]
        self.repository = MongoRepository(database)
        self.app = create_app(
            repository=self.repository,
            jwt_secret="test-secret-key-that-is-at-least-32-characters",
            jwt_algorithm="HS256",
            jwt_expire_minutes=60,
        )
        self.client = TestClient(self.app)

    def _register_staff(self):
        response = self.client.post(
            "/auth/register",
            json={
                "email": "staff@example.com",
                "password": "staff-password-123",
            },
        )
        self.assertEqual(response.status_code, 201)
        login = self.client.post(
            "/auth/login",
            json={
                "email": "staff@example.com",
                "password": "staff-password-123",
            },
        )
        self.assertEqual(login.status_code, 200)
        return login.json()["access_token"]

    def _create_admin(self):
        self.repository.create_user(
            "admin@example.com",
            hash_password("admin-password-123"),
            role="admin",
        )
        login = self.client.post(
            "/auth/login",
            json={
                "email": "admin@example.com",
                "password": "admin-password-123",
            },
        )
        self.assertEqual(login.status_code, 200)
        return login.json()["access_token"]

    def test_registration_login_me_logout_and_expiration(self):
        token = self._register_staff()
        me = self.client.get(
            "/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["user"]["role"], "staff")

        logout = self.client.post(
            "/auth/logout",
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(logout.status_code, 200)
        revoked = self.client.get(
            "/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(revoked.status_code, 401)

        expired_token, _ = create_access_token(
            "000000000000000000000000",
            "expired@example.com",
            "staff",
            "test-secret-key-that-is-at-least-32-characters",
            "HS256",
            -1,
        )
        expired = self.client.get(
            "/auth/me",
            headers={"Authorization": f"Bearer {expired_token}"},
        )
        self.assertEqual(expired.status_code, 401)

    def test_staff_cannot_import_and_admin_import_is_duplicate_safe(self):
        staff_token = self._register_staff()
        csv_content = (
            "Invoice ID,Branch,City,Customer Type,Gender,Product Line,"
            "Unit Price,Quantity,Tax,Total,Date,Time,Payment Method,Rating\n"
            "TEST-1,A,City A,Member,Female,Food,10,2,1,21,"
            "2025-01-01,12:00,Cash,8\n"
        ).encode("utf-8")
        staff_import = self.client.post(
            "/sales/import",
            headers={"Authorization": f"Bearer {staff_token}"},
            files={"file": ("sales.csv", csv_content, "text/csv")},
        )
        self.assertEqual(staff_import.status_code, 403)

        admin_token = self._create_admin()
        first = self.client.post(
            "/sales/import",
            headers={"Authorization": f"Bearer {admin_token}"},
            files={"file": ("sales.csv", csv_content, "text/csv")},
        )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json()["newly_imported_details"], 1)

        duplicate = self.client.post(
            "/sales/import",
            headers={"Authorization": f"Bearer {admin_token}"},
            files={"file": ("sales.csv", csv_content, "text/csv")},
        )
        self.assertEqual(duplicate.status_code, 200)
        self.assertEqual(duplicate.json()["newly_imported_details"], 0)

        sales = self.client.get(
            "/sales",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        self.assertEqual(sales.status_code, 200)
        self.assertEqual(len(sales.json()["sales"]), 1)

    def test_report_save_and_history_are_owner_scoped(self):
        token = self._register_staff()
        response = self.client.post(
            "/reports",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "report_type": "Filtered report",
                "filters": {"branches": ["A"]},
                "payload": {"summary": {"total_revenue": 21}},
            },
        )
        self.assertEqual(response.status_code, 201)
        history = self.client.get(
            "/reports",
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(history.status_code, 200)
        self.assertEqual(len(history.json()["reports"]), 1)

    def test_dashboard_sales_preview_password_and_exports(self):
        admin_token = self._create_admin()
        headers = {"Authorization": f"Bearer {admin_token}"}
        csv_content = (
            "Invoice ID,Branch,City,Customer Type,Gender,Product Line,"
            "Unit Price,Quantity,Tax,Total,Date,Time,Payment Method,Rating\n"
            "TEST-1,A,City A,Member,Female,Food,10,2,1,21,"
            "2025-01-01,12:00,Cash,8\n"
        ).encode("utf-8")

        preview = self.client.post(
            "/sales/import/preview",
            headers=headers,
            files={"file": ("sales.csv", csv_content, "text/csv")},
        )
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.json()["importable_rows"], 1)
        self.assertEqual(preview.json()["invalid_rows"], 0)

        imported = self.client.post(
            "/sales/import",
            headers=headers,
            files={"file": ("sales.csv", csv_content, "text/csv")},
        )
        self.assertEqual(imported.status_code, 200)

        dashboard = self.client.get(
            "/dashboard/overview",
            headers=headers,
        )
        self.assertEqual(dashboard.status_code, 200)
        self.assertEqual(dashboard.json()["kpis"]["total_revenue"], 21)
        self.assertEqual(dashboard.json()["kpis"]["total_transactions"], 1)
        self.assertEqual(dashboard.json()["category"][0]["Product Line"], "Food")

        sales = self.client.get(
            "/sales?page=1&page_size=10&search=TEST-1",
            headers=headers,
        )
        self.assertEqual(sales.status_code, 200)
        self.assertEqual(sales.json()["total"], 1)
        self.assertEqual(sales.json()["sales"][0]["Invoice ID"], "TEST-1")

        detail = self.client.get("/sales/TEST-1", headers=headers)
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["sale"]["Total"], 21)

        changed = self.client.post(
            "/auth/password",
            headers=headers,
            json={
                "current_password": "admin-password-123",
                "new_password": "changed-admin-password-123",
            },
        )
        self.assertEqual(changed.status_code, 200)

        csv_export = self.client.get(
            "/reports/export?format=csv",
            headers=headers,
        )
        self.assertEqual(csv_export.status_code, 200)
        self.assertIn("Invoice ID", csv_export.text)

        pdf_export = self.client.get(
            "/reports/export?format=pdf",
            headers=headers,
        )
        self.assertEqual(pdf_export.status_code, 200)
        self.assertTrue(pdf_export.content.startswith(b"%PDF"))


class CSVImportTests(unittest.TestCase):
    def test_invalid_csv_is_reported_before_repository_use(self):
        class FakeRepository:
            def import_sales_rows(self, rows):
                raise AssertionError(
                    f"Invalid input reached repository: {rows}"
                )

        with self.assertRaises(CSVImportError):
            import_sales_csv(
                b"Invoice ID,Total\nTEST-1,10\n",
                FakeRepository(),
            )

    def test_password_hashes_are_not_plain_text(self):
        from database.auth import verify_password

        password_hash = hash_password("a-secure-password")
        self.assertNotEqual(password_hash, "a-secure-password")
        self.assertTrue(verify_password("a-secure-password", password_hash))
        self.assertFalse(verify_password("wrong-password", password_hash))


if __name__ == "__main__":
    unittest.main()
