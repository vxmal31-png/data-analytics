"""Chronological evaluation and forecasts for several sales regressors."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LinearRegression
from sklearn.metrics import (
    mean_absolute_error,
    mean_squared_error,
    r2_score,
)
from sklearn.tree import DecisionTreeRegressor

from ml_prediction import MINIMUM_DAILY_RECORDS, prepare_daily_sales

RANDOM_STATE = 42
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
METRIC_COLUMNS = ["Model", "MAE", "MSE", "RMSE", "R²"]
PREDICTION_COLUMNS = [
    "Date",
    "Actual Sales",
    "Linear Regression",
    "Decision Tree Regressor",
    "Random Forest Regressor",
]


@dataclass
class ModelComparisonResult:
    """Evaluation and forecast data shared with the dashboard."""

    status: Literal["ready", "insufficient_data"]
    message: str
    daily_sales: pd.DataFrame
    metrics: pd.DataFrame
    actual_vs_predicted: pd.DataFrame
    forecasts: dict[str, pd.DataFrame]
    best_model: str | None
    split_date: pd.Timestamp | None


def _build_models() -> dict[str, object]:
    return {
        "Linear Regression": LinearRegression(),
        "Decision Tree Regressor": DecisionTreeRegressor(
            max_depth=6,
            min_samples_leaf=3,
            random_state=RANDOM_STATE,
        ),
        "Random Forest Regressor": RandomForestRegressor(
            n_estimators=200,
            max_depth=8,
            min_samples_leaf=2,
            random_state=RANDOM_STATE,
        ),
    }


def _feature_row(
    target_date: pd.Timestamp,
    history: list[float],
    origin_date: pd.Timestamp,
) -> dict[str, float]:
    weekday_angle = 2 * np.pi * target_date.day_of_week / 7
    days_in_year = 366 if target_date.is_leap_year else 365
    year_angle = 2 * np.pi * (target_date.day_of_year - 1) / days_in_year
    return {
        "trend": float((target_date - origin_date).days),
        "weekday_sin": float(np.sin(weekday_angle)),
        "weekday_cos": float(np.cos(weekday_angle)),
        "year_sin": float(np.sin(year_angle)),
        "year_cos": float(np.cos(year_angle)),
        "lag_1": float(history[-1]),
        "lag_7": float(history[-7]),
        "rolling_mean_7": float(np.mean(history[-7:])),
    }


def _make_supervised_data(
    daily_sales: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.Series]:
    dates = pd.DatetimeIndex(daily_sales["Date"])
    values = daily_sales["Daily Sales"].astype(float).tolist()
    origin_date = dates[0]
    rows = [
        _feature_row(dates[index], values[:index], origin_date)
        for index in range(7, len(daily_sales))
    ]
    targets = values[7:]
    return (
        pd.DataFrame(rows, columns=FEATURE_COLUMNS),
        pd.Series(targets, dtype=float),
    )


def _recursive_predict(
    model: object,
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
) -> ModelComparisonResult:
    return ModelComparisonResult(
        status="insufficient_data",
        message=message,
        daily_sales=daily_sales,
        metrics=pd.DataFrame(columns=METRIC_COLUMNS),
        actual_vs_predicted=pd.DataFrame(columns=PREDICTION_COLUMNS),
        forecasts={},
        best_model=None,
        split_date=None,
    )


def run_model_comparison(data: pd.DataFrame) -> ModelComparisonResult:
    """Evaluate all models on the same chronological holdout and forecast."""
    daily_sales = prepare_daily_sales(data)
    if daily_sales.empty:
        return _insufficient_result(
            "There are no valid dated sales values to compare.", daily_sales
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
            "Not enough dated history remains for a chronological train/test split.",
            daily_sales,
        )

    train_features = features.iloc[:train_count]
    train_targets = targets.iloc[:train_count]
    test_dates = pd.DatetimeIndex(daily_sales["Date"].iloc[test_start_index:])
    sales_values = daily_sales["Daily Sales"].astype(float).tolist()
    origin_date = pd.Timestamp(daily_sales["Date"].iloc[0])
    actual_values = sales_values[test_start_index:]
    prediction_frame = pd.DataFrame(
        {"Date": test_dates, "Actual Sales": actual_values}
    )
    metric_rows: list[dict[str, float | str]] = []
    models = _build_models()

    for name, model in models.items():
        model.fit(train_features, train_targets)
        predictions = _recursive_predict(
            model,
            sales_values[:test_start_index],
            test_dates,
            origin_date,
        )
        prediction_frame[name] = predictions
        mse = float(mean_squared_error(actual_values, predictions))
        metric_rows.append(
            {
                "Model": name,
                "MAE": float(mean_absolute_error(actual_values, predictions)),
                "MSE": mse,
                "RMSE": float(np.sqrt(mse)),
                "R²": float(r2_score(actual_values, predictions)),
            }
        )

    metric_table = pd.DataFrame(metric_rows, columns=METRIC_COLUMNS).sort_values(
        ["RMSE", "Model"], ascending=[True, True], kind="stable"
    ).reset_index(drop=True)
    best_model = str(metric_table.iloc[0]["Model"])

    future_dates = pd.date_range(
        pd.Timestamp(daily_sales["Date"].iloc[-1]) + pd.Timedelta(days=1),
        periods=FORECAST_DAYS,
        freq="D",
    )
    forecasts: dict[str, pd.DataFrame] = {}
    for name, model in _build_models().items():
        model.fit(features, targets)
        future_predictions = _recursive_predict(
            model,
            sales_values,
            future_dates,
            origin_date,
        )
        forecasts[name] = pd.DataFrame(
            {"Date": future_dates, "Predicted Sales": future_predictions}
        )

    return ModelComparisonResult(
        status="ready",
        message=(
            "Forecasts use historical data and recursive predictions. "
            "They are estimates, not guaranteed sales."
        ),
        daily_sales=daily_sales,
        metrics=metric_table,
        actual_vs_predicted=prediction_frame[PREDICTION_COLUMNS],
        forecasts=forecasts,
        best_model=best_model,
        split_date=test_dates[0],
    )


def build_forecast_report(
    result: ModelComparisonResult, model_name: str, forecast_days: int
) -> pd.DataFrame:
    """Return a validated 7- or 30-day forecast for the chosen model."""
    if forecast_days not in (7, 30):
        raise ValueError("forecast_days must be 7 or 30.")
    if result.status != "ready" or model_name not in result.forecasts:
        raise ValueError("Choose a model from a ready comparison result.")
    forecast = result.forecasts[model_name].head(forecast_days).copy()
    forecast.insert(0, "Model", model_name)
    forecast["Forecast Horizon Days"] = forecast_days
    return forecast


def build_model_predictions_report(
    result: ModelComparisonResult, model_name: str, forecast_days: int
) -> pd.DataFrame:
    """Combine the selected model's holdout predictions and future forecast."""
    forecast = build_forecast_report(result, model_name, forecast_days)
    holdout = result.actual_vs_predicted[
        ["Date", "Actual Sales", model_name]
    ].rename(columns={model_name: "Predicted Sales"})
    holdout.insert(0, "Result Type", "Holdout")
    holdout.insert(2, "Model", model_name)
    holdout["Prediction Error"] = (
        holdout["Predicted Sales"] - holdout["Actual Sales"]
    )
    holdout["Absolute Error"] = holdout["Prediction Error"].abs()
    holdout["Forecast Horizon Days"] = pd.NA

    forecast.insert(0, "Result Type", f"Forecast - next {forecast_days} days")
    forecast["Actual Sales"] = np.nan
    forecast["Prediction Error"] = np.nan
    forecast["Absolute Error"] = np.nan
    columns = [
        "Result Type",
        "Date",
        "Model",
        "Actual Sales",
        "Predicted Sales",
        "Prediction Error",
        "Absolute Error",
        "Forecast Horizon Days",
    ]
    return pd.concat([holdout, forecast], ignore_index=True).reindex(
        columns=columns
    )


def build_evaluation_report(
    result: ModelComparisonResult,
) -> dict[str, pd.DataFrame]:
    """Create the tables for the downloadable Excel evaluation workbook."""
    if result.status != "ready":
        return {
            "Metrics": result.metrics.copy(),
            "Holdout predictions": result.actual_vs_predicted.copy(),
        }
    return {
        "Metrics": result.metrics.copy(),
        "Holdout predictions": result.actual_vs_predicted.copy(),
        "Best model forecast": build_forecast_report(
            result, result.best_model or "", 30
        ),
    }
