"""Validated, idempotent CSV-to-MongoDB sales import."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json

import pandas as pd

from data_cleaning import REQUIRED_COLUMNS, clean_dataframe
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
    invalid_rows: int = 0
    duplicate_rows: int = 0
    existing_duplicates: int = 0
    invalid_details: list[dict[str, object]] | None = None


@dataclass(frozen=True)
class CSVImportAnalysis:
    source_rows: int
    valid_rows: int
    importable_rows: int
    invalid_rows: int
    duplicate_rows: int
    existing_duplicates: int
    columns: list[str]
    preview: list[dict[str, object]]
    invalid_details: list[dict[str, object]]
    missing_values: dict[str, int]
    source_keys: list[str]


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


def _serializable_preview(data: pd.DataFrame) -> list[dict[str, object]]:
    preview = data.head(8).copy()
    for column in preview.columns:
        if pd.api.types.is_datetime64_any_dtype(preview[column]):
            preview[column] = preview[column].dt.strftime("%Y-%m-%d")
    return preview.where(pd.notna(preview), None).to_dict(orient="records")


def analyze_sales_csv(
    csv_content: bytes,
    repository: MongoRepository,
) -> CSVImportAnalysis:
    if not csv_content:
        raise CSVImportError("The uploaded CSV file is empty.")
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

    raw_data.columns = [str(column).strip() for column in raw_data.columns]
    missing_columns = [
        column for column in REQUIRED_COLUMNS if column not in raw_data.columns
    ]
    if missing_columns:
        raise CSVImportError(
            "Dataset is missing required columns: " + ", ".join(missing_columns)
        )

    invalid_mask = (
        raw_data["Invoice ID"].isna()
        | raw_data["Date"].isna()
        | raw_data["Unit Price"].isna()
        | raw_data["Quantity"].isna()
    )
    parsed_dates = pd.to_datetime(raw_data["Date"], errors="coerce")
    parsed_unit_price = pd.to_numeric(raw_data["Unit Price"], errors="coerce")
    parsed_quantity = pd.to_numeric(raw_data["Quantity"], errors="coerce")
    invalid_mask = (
        invalid_mask
        | parsed_dates.isna()
        | parsed_unit_price.isna()
        | parsed_quantity.isna()
        | (parsed_unit_price <= 0)
        | (parsed_quantity <= 0)
    )
    invalid_data = raw_data.loc[invalid_mask].copy()
    invalid_details = []
    for index, record in invalid_data.head(20).iterrows():
        reasons = []
        if pd.isna(record["Invoice ID"]):
            reasons.append("Invoice ID is missing")
        if pd.isna(record["Date"]) or pd.isna(parsed_dates.loc[index]):
            reasons.append("Date is missing or invalid")
        if pd.isna(record["Unit Price"]) or pd.isna(parsed_unit_price.loc[index]):
            reasons.append("Unit Price is missing or invalid")
        elif parsed_unit_price.loc[index] <= 0:
            reasons.append("Unit Price must be greater than zero")
        if pd.isna(record["Quantity"]) or pd.isna(parsed_quantity.loc[index]):
            reasons.append("Quantity is missing or invalid")
        elif parsed_quantity.loc[index] <= 0:
            reasons.append("Quantity must be greater than zero")
        invalid_details.append({
            "row": int(index) + 2,
            "invoice_id": str(record.get("Invoice ID", "")),
            "reasons": reasons,
        })

    valid_raw = raw_data.loc[~invalid_mask].copy()
    if valid_raw.empty:
        raise CSVImportError(
            "No valid sales rows remain after validation."
        )
    try:
        cleaned = clean_dataframe(valid_raw)
    except ValueError as error:
        raise CSVImportError(f"CSV validation failed: {error}") from error

    import_rows = _build_import_rows(cleaned)
    source_keys = [str(row["source_row_key"]) for row in import_rows]
    duplicate_rows = len(valid_raw) - len(import_rows)
    existing_keys = repository.find_existing_source_keys(source_keys)
    existing_duplicates = sum(
        1 for key in source_keys if key in existing_keys
    )
    importable_rows = len(import_rows) - existing_duplicates
    missing_values = {
        column: int(raw_data[column].isna().sum())
        for column in raw_data.columns
        if raw_data[column].isna().sum()
    }
    return CSVImportAnalysis(
        source_rows=len(raw_data),
        valid_rows=len(import_rows),
        importable_rows=importable_rows,
        invalid_rows=int(invalid_mask.sum()),
        duplicate_rows=duplicate_rows,
        existing_duplicates=existing_duplicates,
        columns=list(raw_data.columns),
        preview=_serializable_preview(cleaned),
        invalid_details=invalid_details,
        missing_values=missing_values,
        source_keys=source_keys,
    )


def import_sales_csv(
    csv_content: bytes,
    repository: MongoRepository,
    batch_size: int = DEFAULT_IMPORT_BATCH_SIZE,
) -> CSVImportSummary:
    if batch_size < 1:
        raise ValueError("batch_size must be greater than zero.")
    analysis = analyze_sales_csv(csv_content, repository)
    valid_raw = pd.read_csv(BytesIO(csv_content))
    valid_raw.columns = [str(column).strip() for column in valid_raw.columns]
    try:
        sales = clean_dataframe(valid_raw)
    except ValueError as error:
        raise CSVImportError(f"CSV validation failed: {error}") from error
    import_rows = _build_import_rows(sales)
    existing_keys = repository.find_existing_source_keys(
        [str(row["source_row_key"]) for row in import_rows]
    )
    import_rows = [
        row for row in import_rows
        if str(row["source_row_key"]) not in existing_keys
    ]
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
        source_rows=analysis.source_rows,
        valid_rows=analysis.valid_rows,
        skipped_rows=analysis.invalid_rows + analysis.duplicate_rows + analysis.existing_duplicates,
        newly_imported_details=imported_details,
        invalid_rows=analysis.invalid_rows,
        duplicate_rows=analysis.duplicate_rows,
        existing_duplicates=analysis.existing_duplicates,
        invalid_details=analysis.invalid_details,
    )
