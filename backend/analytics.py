"""MongoDB sales analytics helpers."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any

import pandas as pd

from analysis import build_analysis


def _serialize_table(table: pd.DataFrame) -> list[dict[str, Any]]:
    return table.where(pd.notna(table), None).to_dict(orient="records")


def build_dashboard_payload(
    rows: list[dict[str, Any]],
) -> dict[str, Any]:
    if not rows:
        return {
            "kpis": {
                "total_revenue": 0,
                "total_transactions": 0,
                "total_quantity": 0,
                "average_sale": 0,
            },
            "monthly": [],
            "category": [],
            "branch": [],
            "payment_method": [],
            "yearly": [],
            "recent": [],
        }

    frame = pd.DataFrame(rows)
    frame["Date"] = pd.to_datetime(frame["Date"], errors="coerce")
    frame["Total"] = pd.to_numeric(frame["Total"], errors="coerce").fillna(0)
    frame["Quantity"] = pd.to_numeric(frame["Quantity"], errors="coerce").fillna(0)
    frame["Rating"] = pd.to_numeric(frame["Rating"], errors="coerce").fillna(0)
    frame["Unit Price"] = pd.to_numeric(frame["Unit Price"], errors="coerce").fillna(0)
    frame["Tax"] = pd.to_numeric(frame["Tax"], errors="coerce").fillna(0)
    result = build_analysis(frame)
    kpis = result["kpis"]
    return {
        "kpis": {
            "total_revenue": float(kpis["total_revenue"]),
            "total_transactions": int(kpis["total_transactions"]),
            "total_quantity": int(kpis["total_quantity"]),
            "average_sale": float(kpis["average_sale"]),
        },
        "monthly": _serialize_table(result["monthly"]),
        "category": _serialize_table(result["category"]),
        "branch": _serialize_table(result["branch"]),
        "payment_method": _serialize_table(result["payment_method"]),
        "yearly": _serialize_table(result["yearly"]),
        "recent": rows[:10],
    }


def filters_from_query(
    start_date: str | None,
    end_date: str | None,
    branch: str | None,
    category: str | None,
    payment_method: str | None,
) -> dict[str, str]:
    filters: dict[str, str] = {}
    for key, value in (
        ("start_date", start_date),
        ("end_date", end_date),
        ("branch", branch),
        ("category", category),
        ("payment_method", payment_method),
    ):
        if value:
            filters[key] = value.strip()
    for key in ("start_date", "end_date"):
        if key in filters:
            try:
                date.fromisoformat(filters[key])
            except ValueError as error:
                raise ValueError(f"{key} must use YYYY-MM-DD format.") from error
    if (
        filters.get("start_date")
        and filters.get("end_date")
        and filters["start_date"] > filters["end_date"]
    ):
        raise ValueError("start_date must be on or before end_date.")
    return filters
