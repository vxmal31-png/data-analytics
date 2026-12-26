"""Validated, idempotent CSV-to-MongoDB sales import."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json

import pandas as pd

from data_cleaning import clean_dataframe
from database.errors import CSVImportError, MongoOperationError
from database.mongo_repository import MongoRepository

DEFAULT_IMPORT_BATCH_SIZE = 200
INVOICE_FIELDS = [
    "Branch",
    "City",
    "Customer Type",
    "Gender",
    "Date",
    "Time",
    "Payment Method",
    "Rating",
]


@dataclass(frozen=True)
class CSVImportSummary:
    source_rows: int
    valid_rows: int
    skipped_rows: int
    newly_imported_details: int


def _validate_invoice_rows(sales: pd.DataFrame) -> None:
    for invoice_id, group in sales.groupby("Invoice ID", sort=False):
        inconsistent = [
            field
            for field in INVOICE_FIELDS
            if group[field].nunique(dropna=False) > 1
        ]
        if inconsistent:
            raise CSVImportError(
                f"Invoice {invoice_id!r} has conflicting values for: "
                + ", ".join(inconsistent)
            )


def _build_import_rows(sales: pd.DataFrame) -> list[dict[str, object]]:
    _validate_invoice_rows(sales)
    rows = []
    for record in sales.to_dict(orient="records"):
        import_row = {
            "Invoice ID": str(record["Invoice ID"]),
            "Branch": str(record["Branch"]),
            "City": str(record["City"]),
            "Customer Type": str(record["Customer Type"]),
            "Gender": str(record["Gender"]),
            "Product Line": str(record["Product Line"]),
            "Unit Price": float(record["Unit Price"]),
            "Quantity": int(record["Quantity"]),
            "Tax": float(record["Tax"]),
            "Total": float(record["Total"]),
            "Date": pd.Timestamp(record["Date"]).date().isoformat(),
            "Time": str(record["Time"]),
            "Payment Method": str(record["Payment Method"]),
            "Rating": float(record["Rating"]),
        }
        import_row["source_row_key"] = sha256(
            json.dumps(
                import_row,
                sort_keys=True,
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        rows.append(import_row)
    return rows


def import_sales_csv(
    csv_content: bytes,
    repository: MongoRepository,
    batch_size: int = DEFAULT_IMPORT_BATCH_SIZE,
) -> CSVImportSummary:
    if not csv_content:
        raise CSVImportError("The uploaded CSV file is empty.")
    if batch_size < 1:
        raise ValueError("batch_size must be greater than zero.")
    try:
        raw_data = pd.read_csv(BytesIO(csv_content))
    except (
        pd.errors.EmptyDataError,
        pd.errors.ParserError,
        UnicodeDecodeError,
    ) as error:
        raise CSVImportError(
            "The uploaded file could not be parsed as a UTF-8 CSV."
        ) from error
    if raw_data.empty:
        raise CSVImportError("The uploaded CSV contains no sales rows.")
    try:
        sales = clean_dataframe(raw_data)
    except ValueError as error:
        raise CSVImportError(f"CSV validation failed: {error}") from error
    if sales.empty:
        raise CSVImportError("No valid sales rows remain after cleaning.")

    import_rows = _build_import_rows(sales)
    imported_details = 0
    try:
        for offset in range(0, len(import_rows), batch_size):
            imported_details += repository.import_sales_rows(
                import_rows[offset : offset + batch_size]
            )
    except MongoOperationError as error:
        raise CSVImportError(
            f"CSV import stopped after {imported_details:,} new row(s). "
            "Previously committed batches are safe to retry."
        ) from error
    return CSVImportSummary(
        source_rows=len(raw_data),
        valid_rows=len(import_rows),
        skipped_rows=len(raw_data) - len(import_rows),
        newly_imported_details=imported_details,
    )
