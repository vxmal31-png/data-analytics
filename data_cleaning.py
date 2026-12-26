"""Load, generate, and clean supermarket sales data."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_DATA_PATH = PROJECT_DIR / "dataset" / "supermarket_sales.csv"
REQUIRED_COLUMNS = [
    "Invoice ID",
    "Branch",
    "City",
    "Customer Type",
    "Gender",
    "Product Line",
    "Unit Price",
    "Quantity",
    "Tax",
    "Total",
    "Date",
    "Time",
    "Payment Method",
    "Rating",
]


def generate_sample_data(
    n_records: int = 1200, seed: int = 42
) -> pd.DataFrame:
    """Create reproducible demonstration data with the requested columns."""
    if n_records < 1:
        raise ValueError("n_records must be at least 1.")

    rng = np.random.default_rng(seed)
    branches = rng.choice(["A", "B", "C"], size=n_records)
    city_by_branch = {"A": "Yangon", "B": "Mandalay", "C": "Naypyitaw"}
    unit_price = np.round(rng.uniform(10.0, 100.0, size=n_records), 2)
    quantity = rng.integers(1, 11, size=n_records)
    subtotal = unit_price * quantity
    tax = np.round(subtotal * 0.05, 2)
    dates = pd.Timestamp("2025-01-01") + pd.to_timedelta(
        rng.integers(0, 365, size=n_records), unit="D"
    )
    times = rng.integers(0, 24 * 60, size=n_records)

    return pd.DataFrame(
        {
            "Invoice ID": [f"INV-{number:05d}" for number in range(1, n_records + 1)],
            "Branch": branches,
            "City": [city_by_branch[branch] for branch in branches],
            "Customer Type": rng.choice(
                ["Member", "Normal"], size=n_records, p=[0.5, 0.5]
            ),
            "Gender": rng.choice(["Female", "Male"], size=n_records),
            "Product Line": rng.choice(
                [
                    "Food and beverages",
                    "Fashion accessories",
                    "Electronic accessories",
                    "Sports and travel",
                    "Home and lifestyle",
                    "Health and beauty",
                ],
                size=n_records,
            ),
            "Unit Price": unit_price,
            "Quantity": quantity,
            "Tax": tax,
            "Total": np.round(subtotal + tax, 2),
            "Date": dates.strftime("%Y-%m-%d"),
            "Time": [f"{minute // 60:02d}:{minute % 60:02d}" for minute in times],
            "Payment Method": rng.choice(
                ["Cash", "Credit card", "E-wallet"], size=n_records
            ),
            "Rating": np.round(rng.uniform(4.0, 10.0, size=n_records), 1),
        }
    )


def clean_dataframe(raw_data: pd.DataFrame) -> pd.DataFrame:
    """Validate columns, remove unusable rows, and standardize field values."""
    data = raw_data.copy()
    data.columns = [str(column).strip() for column in data.columns]
    missing_columns = [column for column in REQUIRED_COLUMNS if column not in data]
    if missing_columns:
        raise ValueError(
            "Dataset is missing required columns: " + ", ".join(missing_columns)
        )

    data = data[REQUIRED_COLUMNS].drop_duplicates().copy()
    text_columns = [
        "Invoice ID",
        "Branch",
        "City",
        "Customer Type",
        "Gender",
        "Product Line",
        "Time",
        "Payment Method",
    ]
    for column in text_columns:
        data[column] = data[column].astype("string").str.strip()
        data[column] = data[column].replace("", pd.NA)

    data["Date"] = pd.to_datetime(data["Date"], errors="coerce")
    for column in ["Unit Price", "Quantity", "Tax", "Total", "Rating"]:
        data[column] = pd.to_numeric(data[column], errors="coerce")

    # Invoice and date identify a usable transaction; discard rows without them.
    data = data.dropna(subset=["Invoice ID", "Date"])
    data = data.dropna(subset=["Unit Price", "Quantity"])
    data = data[(data["Unit Price"] > 0) & (data["Quantity"] > 0)].copy()
    if data.empty:
        raise ValueError("No valid sales records remain after cleaning.")

    data["Quantity"] = data["Quantity"].round().astype("int64")
    for column in [
        "Branch",
        "City",
        "Customer Type",
        "Gender",
        "Product Line",
        "Payment Method",
    ]:
        mode = data[column].mode(dropna=True)
        fallback = mode.iloc[0] if not mode.empty else "Unknown"
        data[column] = data[column].fillna(fallback)
    data["Time"] = data["Time"].fillna("Unknown")

    subtotal = data["Unit Price"] * data["Quantity"]
    invalid_tax = data["Tax"].isna() | (data["Tax"] < 0)
    data.loc[invalid_tax, "Tax"] = (subtotal[invalid_tax] * 0.05).round(2)
    invalid_total = (
        data["Total"].isna()
        | (data["Total"] <= 0)
        | (data["Total"] < subtotal)
    )
    data.loc[invalid_total, "Total"] = (
        subtotal[invalid_total] + data.loc[invalid_total, "Tax"]
    ).round(2)

    valid_ratings = data["Rating"].between(0, 10)
    rating_median = data.loc[valid_ratings, "Rating"].median()
    if pd.isna(rating_median):
        rating_median = 0.0
    data.loc[~valid_ratings, "Rating"] = rating_median
    data["Rating"] = data["Rating"].round(1)

    return data.sort_values("Date").reset_index(drop=True)


def load_and_clean_data(file_path: str | Path = DEFAULT_DATA_PATH) -> pd.DataFrame:
    """Load a CSV, creating the documented sample dataset if it is absent."""
    path = Path(file_path)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        generate_sample_data().to_csv(path, index=False)
    raw_data = pd.read_csv(path)
    return clean_dataframe(raw_data)
