"""HTTP client for the FastAPI backend."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from database.errors import APIError


@dataclass(frozen=True)
class AuthResult:
    token: str
    user: dict[str, Any]


class MarketPulseAPIClient:
    """Talk to the backend using JWT authentication."""

    def __init__(self, base_url: str, timeout: float = 15.0) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout

    def _request(
        self,
        method: str,
        path: str,
        token: str | None = None,
        **kwargs: Any,
    ) -> Any:
        headers = kwargs.pop("headers", {})
        if token:
            headers = {**headers, "Authorization": f"Bearer {token}"}
        try:
            response = httpx.request(
                method,
                f"{self._base_url}{path}",
                headers=headers,
                timeout=self._timeout,
                **kwargs,
            )
        except (httpx.HTTPError, OSError) as error:
            raise APIError(
                "Could not reach the MarketPulse API. Confirm the backend "
                "server is running and MARKETPULSE_API_URL is correct."
            ) from error
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail", "API request failed.")
            except ValueError:
                detail = "API request failed."
            raise APIError(str(detail))
        if response.status_code == 204:
            return None
        try:
            return response.json()
        except ValueError as error:
            raise APIError("The API returned an invalid JSON response.") from error

    def register(self, email: str, password: str) -> dict[str, Any]:
        return self._request(
            "POST",
            "/auth/register",
            json={"email": email, "password": password},
        )

    def login(self, email: str, password: str) -> AuthResult:
        result = self._request(
            "POST",
            "/auth/login",
            json={"email": email, "password": password},
        )
        return AuthResult(
            token=str(result["access_token"]),
            user=dict(result["user"]),
        )

    def me(self, token: str) -> dict[str, Any]:
        result = self._request("GET", "/auth/me", token=token)
        return dict(result["user"])

    def logout(self, token: str) -> None:
        self._request("POST", "/auth/logout", token=token)

    def fetch_sales(self, token: str) -> list[dict[str, Any]]:
        result = self._request("GET", "/sales", token=token)
        return list(result["sales"])

    def import_csv(self, token: str, csv_content: bytes) -> dict[str, int]:
        result = self._request(
            "POST",
            "/sales/import",
            token=token,
            files={
                "file": (
                    "marketpulse_sales.csv",
                    csv_content,
                    "text/csv",
                )
            },
        )
        return dict(result)

    def save_report(
        self,
        token: str,
        report_type: str,
        filters: dict[str, Any],
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        result = self._request(
            "POST",
            "/reports",
            token=token,
            json={
                "report_type": report_type,
                "filters": filters,
                "payload": payload,
            },
        )
        return dict(result["report"])

    def list_reports(self, token: str) -> list[dict[str, Any]]:
        result = self._request("GET", "/reports", token=token)
        return list(result["reports"])
