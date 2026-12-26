"""Load a user-uploaded local CSV without changing the source file."""

from __future__ import annotations

from io import BytesIO

import pandas as pd

from data_cleaning import clean_dataframe


class LocalCSVError(ValueError):
    """Raised when an uploaded local CSV cannot be analyzed safely."""


def load_local_csv(csv_content: bytes) -> pd.DataFrame:
    """Parse and clean uploaded bytes in memory."""
    if not csv_content:
        raise LocalCSVError("The uploaded CSV file is empty.")
    try:
        raw_data = pd.read_csv(BytesIO(csv_content))
    except (
        pd.errors.EmptyDataError,
        pd.errors.ParserError,
        UnicodeDecodeError,
        ValueError,
    ) as error:
        raise LocalCSVError(
            "The uploaded file could not be parsed as a UTF-8 CSV."
        ) from error
    if raw_data.empty:
        raise LocalCSVError("The uploaded CSV contains no sales rows.")
    try:
        return clean_dataframe(raw_data)
    except ValueError as error:
        raise LocalCSVError(f"Local CSV validation failed: {error}") from error
