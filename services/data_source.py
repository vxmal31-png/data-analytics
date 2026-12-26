"""Map MongoDB sales records into the shared dashboard schema."""

from __future__ import annotations

import pandas as pd

from data_cleaning import REQUIRED_COLUMNS, clean_dataframe
from database.errors import MongoOperationError
from database.mongo_repository import MongoRepository


def load_mongo_sales(repository: MongoRepository) -> pd.DataFrame:
    records = repository.fetch_sales_data()
    return load_mongo_records(records)


def load_mongo_records(records: list[dict[str, object]]) -> pd.DataFrame:
    if not records:
        return pd.DataFrame(columns=REQUIRED_COLUMNS)
    try:
        return clean_dataframe(pd.DataFrame.from_records(records))
    except ValueError as error:
        raise MongoOperationError(
            "MongoDB returned sales that do not match the dashboard schema."
        ) from error
