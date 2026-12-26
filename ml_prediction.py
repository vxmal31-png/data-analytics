"""Leakage-aware daily supermarket sales forecasts using linear regression."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression
from sklearn.metrics import (
    mean_absolute_error,
    mean_squared_error,
    r2_score,
)

MINIMUM_DAILY_RECORDS = 30
FORECAST_DAYS = 30
FEATURE_COLUMNS = [
    "trend",
    "weekday_sin",
    "weekday_cos",
    "year_sin",
    "year_cos",
    "lag_1",
    "lag_7",
    "rolling_mean_7",
]
DAILY_COLUMNS = ["Date", "Daily Sales"]
BACKTEST_COLUMNS = [
    "Date",
    "Actual Sales",
    "Predicted Sales",
    "Prediction Error",
    "Absolute Error",
]
FORECAST_COLUMNS = ["Date", "Predicted Sales"]


@dataclass
class SalesPredictionResult:
    """Model evaluation and forecast outputs for the selected sales data."""

    status: Literal["ready", "insufficient_data"]
    message: str
    daily_sales: pd.DataFrame
    actual_vs_predicted: pd.DataFrame
    forecast_7_days: pd.DataFrame
    forecast_30_days: pd.DataFrame
    metrics: dict[str, float] | None
    split_date: pd.Timestamp | None


def prepare_daily_sales(data: pd.DataFrame) -> pd.DataFrame:
    """Aggregate valid rows into a complete, zero-filled daily sales series."""
    required = {"Date", "Total"}
    missing = sorted(required.difference(data.columns))
    if missing:
        raise ValueError("Sales data is missing columns: " + ", ".join(missing))

    sales = data[["Date", "Total"]].copy()
    sales["Date"] = pd.to_datetime(
        sales["Date"], errors="coerce", format="mixed"
    ).dt.normalize()
    sales["Total"] = pd.to_numeric(sales["Total"], errors="coerce")
    sales = sales.dropna(subset=["Date", "Total"])
    sales = sales[sales["Total"] >= 0]
    if sales.empty:
        return pd.DataFrame(columns=DAILY_COLUMNS)

    observed = sales.groupby("Date")["Total"].sum().sort_index()
    calendar = pd.date_range(observed.index.min(), observed.index.max(), freq="D")
    daily = (
        observed.reindex(calendar, fill_value=0.0)
        .rename("Daily Sales")
        .rename_axis("Date")
        .reset_index()
    )
    return daily


def _feature_row(
    target_date: pd.Timestamp,
    history: list[float],
    origin_date: pd.Timestamp,
) -> dict[str, float]:
    """Build predictors using only values known before target_date."""
    weekday_angle = 2 * np.pi * target_date.dayofweek / 7
    days_in_year = 366 if target_date.is_leap_year else 365
    year_angle = 2 * np.pi * (target_date.dayofyear - 1) / days_in_year
    recent_values = history[-7:]
    return {
        "trend": float((target_date - origin_date).days),
        "weekday_sin": float(np.sin(weekday_angle)),
        "weekday_cos": float(np.cos(weekday_angle)),
        "year_sin": float(np.sin(year_angle)),
        "year_cos": float(np.cos(year_angle)),
        "lag_1": float(history[-1]),
        "lag_7": float(history[-7]),
        "rolling_mean_7": float(np.mean(recent_values)),
    }


def _make_supervised_data(
    daily_sales: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.Series]:
    dates = pd.DatetimeIndex(daily_sales["Date"])
    values = daily_sales["Daily Sales"].astype(float).tolist()
    origin_date = dates[0]
    rows: list[dict[str, float]] = []
    targets: list[float] = []
    for index in range(7, len(daily_sales)):
        rows.append(_feature_row(dates[index], values[:index], origin_date))
        targets.append(values[index])
    return pd.DataFrame(rows, columns=FEATURE_COLUMNS), pd.Series(targets, dtype=float)


def _recursive_predict(
    model: LinearRegression,
    history: list[float],
    prediction_dates: pd.DatetimeIndex,
    origin_date: pd.Timestamp,
) -> list[float]:
    values = list(history)
    predictions: list[float] = []
    for target_date in prediction_dates:
        features = pd.DataFrame(
            [_feature_row(target_date, values, origin_date)],
            columns=FEATURE_COLUMNS,
        )
        prediction = max(float(model.predict(features)[0]), 0.0)
        predictions.append(prediction)
        values.append(prediction)
    return predictions


def _insufficient_result(
    message: str, daily_sales: pd.DataFrame
) -> SalesPredictionResult:
    empty_backtest = pd.DataFrame(columns=BACKTEST_COLUMNS)
    empty_forecast = pd.DataFrame(columns=FORECAST_COLUMNS)
    return SalesPredictionResult(
        status="insufficient_data",
        message=message,
        daily_sales=daily_sales,
        actual_vs_predicted=empty_backtest,
        forecast_7_days=empty_forecast.copy(),
        forecast_30_days=empty_forecast,
        metrics=None,
        split_date=None,
    )


def run_sales_prediction(data: pd.DataFrame) -> SalesPredictionResult:
    """Evaluate chronologically, then fit on all history for a 30-day forecast.

    Holdout predictions are recursive: after the train/test boundary, each
    predicted day—not the actual test value—is used to predict the next day.
    """
    daily_sales = prepare_daily_sales(data)
    if daily_sales.empty:
        return _insufficient_result(
            "There are no valid dated sales values to model.", daily_sales
        )
    if len(daily_sales) < MINIMUM_DAILY_RECORDS:
        return _insufficient_result(
            f"At least {MINIMUM_DAILY_RECORDS} calendar days are required; "
            f"only {len(daily_sales)} are available.",
            daily_sales,
        )

    features, targets = _make_supervised_data(daily_sales)
    test_size = max(7, int(np.ceil(len(daily_sales) * 0.2)))
    test_start_index = len(daily_sales) - test_size
    target_start_index = 7
    train_count = test_start_index - target_start_index
    if train_count < 10 or test_size < 2:
        return _insufficient_result(
            "Not enough dated history remains for a reliable chronological "
            "train/test split.",
            daily_sales,
        )

    train_features = features.iloc[:train_count]
    train_targets = targets.iloc[:train_count]
    test_dates = pd.DatetimeIndex(daily_sales["Date"].iloc[test_start_index:])
    sales_values = daily_sales["Daily Sales"].astype(float).tolist()

    evaluation_model = LinearRegression()
    evaluation_model.fit(train_features, train_targets)
    test_predictions = _recursive_predict(
        evaluation_model,
        sales_values[:test_start_index],
        test_dates,
        pd.Timestamp(daily_sales["Date"].iloc[0]),
    )
    actual_test_values = sales_values[test_start_index:]
    errors = np.asarray(test_predictions) - np.asarray(actual_test_values)
    metrics = {
        "mae": float(mean_absolute_error(actual_test_values, test_predictions)),
        "mse": float(mean_squared_error(actual_test_values, test_predictions)),
        "rmse": float(np.sqrt(mean_squared_error(actual_test_values, test_predictions))),
        "r2": float(r2_score(actual_test_values, test_predictions)),
    }
    backtest = pd.DataFrame(
        {
            "Date": test_dates,
            "Actual Sales": actual_test_values,
            "Predicted Sales": test_predictions,
            "Prediction Error": errors,
            "Absolute Error": np.abs(errors),
        },
        columns=BACKTEST_COLUMNS,
    )

    # Refit after evaluation so future forecasts can use every historical day.
    forecast_model = LinearRegression()
    forecast_model.fit(features, targets)
    future_dates = pd.date_range(
        pd.Timestamp(daily_sales["Date"].iloc[-1]) + pd.Timedelta(days=1),
        periods=FORECAST_DAYS,
        freq="D",
    )
    future_predictions = _recursive_predict(
        forecast_model,
        sales_values,
        future_dates,
        pd.Timestamp(daily_sales["Date"].iloc[0]),
    )
    forecast = pd.DataFrame(
        {"Date": future_dates, "Predicted Sales": future_predictions},
        columns=FORECAST_COLUMNS,
    )
    split_date = pd.Timestamp(daily_sales["Date"].iloc[test_start_index])
    return SalesPredictionResult(
        status="ready",
        message=(
            "Estimates based on historical daily totals. They are not guaranteed "
            "future sales."
        ),
        daily_sales=daily_sales,
        actual_vs_predicted=backtest,
        forecast_7_days=forecast.head(7).copy(),
        forecast_30_days=forecast,
        metrics=metrics,
        split_date=split_date,
    )


def summarize_forecast(forecast: pd.DataFrame) -> dict[str, object]:
    """Summarize a forecast horizon for the dashboard."""
    if forecast.empty:
        return {
            "total_sales": 0.0,
            "average_daily_sales": 0.0,
            "peak_date": None,
            "peak_sales": 0.0,
        }
    peak_index = forecast["Predicted Sales"].idxmax()
    return {
        "total_sales": float(forecast["Predicted Sales"].sum()),
        "average_daily_sales": float(forecast["Predicted Sales"].mean()),
        "peak_date": pd.Timestamp(forecast.loc[peak_index, "Date"]),
        "peak_sales": float(forecast.loc[peak_index, "Predicted Sales"]),
    }


def build_prediction_report(
    result: SalesPredictionResult, forecast_days: int
) -> pd.DataFrame:
    """Combine holdout predictions and the selected forecast into one CSV table."""
    columns = [
        "Result Type",
        "Date",
        "Actual Sales",
        "Predicted Sales",
        "Prediction Error",
        "Absolute Error",
        "Forecast Horizon Days",
        "MAE",
        "MSE",
        "RMSE",
        "R2",
    ]
    if result.status != "ready" or result.metrics is None:
        return pd.DataFrame(columns=columns)
    if forecast_days not in (7, 30):
        raise ValueError("forecast_days must be 7 or 30.")

    backtest = result.actual_vs_predicted.copy()
    backtest.insert(0, "Result Type", "Backtest")
    backtest["Forecast Horizon Days"] = pd.NA
    forecast = result.forecast_30_days.head(forecast_days).copy()
    forecast.insert(0, "Result Type", f"Forecast - next {forecast_days} days")
    forecast["Actual Sales"] = np.nan
    forecast["Prediction Error"] = np.nan
    forecast["Absolute Error"] = np.nan
    forecast["Forecast Horizon Days"] = forecast_days
    report = pd.concat([backtest, forecast], ignore_index=True)
    for metric_name, metric_value in result.metrics.items():
        report[metric_name.upper()] = metric_value
    return report.reindex(columns=columns)
