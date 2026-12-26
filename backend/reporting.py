"""CSV and PDF report generation from MongoDB sales rows."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import pandas as pd

from business_recommendations import (
    analyze_business_recommendations,
    build_business_csv_report,
    build_business_pdf_report,
)


def _sales_frame(rows: list[dict[str, Any]]) -> pd.DataFrame:
    frame = pd.DataFrame(rows)
    if frame.empty:
        return frame
    frame["Date"] = pd.to_datetime(frame["Date"], errors="coerce")
    for column in ("Unit Price", "Quantity", "Tax", "Total", "Rating"):
        if column in frame:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
    return frame


def build_csv_report(
    rows: list[dict[str, Any]],
    filters: Mapping[str, Any],
) -> bytes:
    frame = _sales_frame(rows)
    if frame.empty:
        return b"Invoice ID,Branch,City,Customer Type,Gender,Product Line,Unit Price,Quantity,Tax,Total,Date,Time,Payment Method,Rating\n"
    export = frame.copy()
    export["Date"] = export["Date"].dt.strftime("%Y-%m-%d")
    return export.to_csv(index=False).encode("utf-8")


def build_pdf_report(
    rows: list[dict[str, Any]],
    filters: Mapping[str, Any],
) -> bytes:
    frame = _sales_frame(rows)
    result = analyze_business_recommendations(frame)
    return build_business_pdf_report(result)
