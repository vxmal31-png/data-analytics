"""Reusable supermarket sales summaries and static chart exports."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns

PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_OUTPUT_DIR = PROJECT_DIR / "outputs"


def _group_sales(data: pd.DataFrame, column: str) -> pd.DataFrame:
    """Summarize revenue, units, and transaction count for one category."""
    if data.empty:
        return pd.DataFrame(columns=[column, "Revenue", "Quantity Sold", "Transactions"])
    return (
        data.groupby(column, dropna=False)
        .agg(
            Revenue=("Total", "sum"),
            **{"Quantity Sold": ("Quantity", "sum")},
            Transactions=("Invoice ID", "nunique"),
        )
        .reset_index()
        .sort_values(["Revenue", column], ascending=[False, True], kind="stable")
        .reset_index(drop=True)
    )


def filter_sales_data(
    data: pd.DataFrame,
    start_date: date | None = None,
    end_date: date | None = None,
    branches: Sequence[str] | None = None,
    cities: Sequence[str] | None = None,
    product_categories: Sequence[str] | None = None,
    customer_types: Sequence[str] | None = None,
) -> pd.DataFrame:
    """Apply dashboard filters consistently and return a separate data frame."""
    filtered = data
    if start_date is not None:
        filtered = filtered[filtered["Date"].dt.date >= start_date]
    if end_date is not None:
        filtered = filtered[filtered["Date"].dt.date <= end_date]

    selections = [
        ("Branch", branches),
        ("City", cities),
        ("Product Line", product_categories),
        ("Customer Type", customer_types),
    ]
    for column, selected_values in selections:
        if selected_values is not None:
            filtered = filtered[filtered[column].isin(selected_values)]
    return filtered.copy()


def build_analysis(data: pd.DataFrame) -> dict[str, object]:
    """Return KPI values and the summary tables used by the dashboard."""
    total_transactions = int(data["Invoice ID"].nunique())
    total_revenue = float(data["Total"].sum())
    kpis = {
        "total_sales": total_transactions,
        "total_transactions": total_transactions,
        "total_revenue": total_revenue,
        "average_sale": (
            total_revenue / total_transactions if total_transactions else 0.0
        ),
        "total_quantity": int(data["Quantity"].sum()),
        "average_rating": float(data["Rating"].mean()) if not data.empty else 0.0,
    }

    category = _group_sales(data, "Product Line")
    branch = _group_sales(data, "Branch")
    city = _group_sales(data, "City")
    gender = _group_sales(data, "Gender")
    customer_type = _group_sales(data, "Customer Type")
    payment_method = _group_sales(data, "Payment Method")
    monthly = pd.DataFrame(columns=["Month", "Revenue", "Quantity Sold"])
    yearly = pd.DataFrame(
        columns=["Year", "Revenue", "Quantity Sold", "Transactions"]
    )
    daily = pd.DataFrame(columns=["Date", "Revenue", "Quantity Sold"])
    if not data.empty:
        monthly = (
            data.assign(Month=data["Date"].dt.to_period("M").astype(str))
            .groupby("Month", as_index=False)
            .agg(Revenue=("Total", "sum"), **{"Quantity Sold": ("Quantity", "sum")})
            .sort_values("Month")
        )
        yearly = (
            data.assign(Year=data["Date"].dt.year)
            .groupby("Year", as_index=False)
            .agg(
                Revenue=("Total", "sum"),
                **{
                    "Quantity Sold": ("Quantity", "sum"),
                    "Transactions": ("Invoice ID", "nunique"),
                },
            )
            .sort_values("Year")
        )
        daily = (
            data.assign(Date=data["Date"].dt.date)
            .groupby("Date", as_index=False)
            .agg(Revenue=("Total", "sum"), **{"Quantity Sold": ("Quantity", "sum")})
            .sort_values("Date")
        )

    latest_year = yearly.iloc[-1] if not yearly.empty else None
    kpis["annual_sales"] = (
        float(latest_year["Revenue"]) if latest_year is not None else 0.0
    )
    kpis["annual_sales_year"] = (
        int(latest_year["Year"]) if latest_year is not None else None
    )

    popular_payment = payment_method.sort_values(
        ["Transactions", "Payment Method"], ascending=[False, True], kind="stable"
    )
    highest_month = monthly.sort_values(
        ["Revenue", "Month"], ascending=[False, True], kind="stable"
    )
    sales_comparison = pd.concat(
        [
            branch.assign(
                Scope="Branch",
                Name=branch["Branch"],
            )[["Scope", "Name", "Revenue", "Quantity Sold", "Transactions"]],
            category.assign(
                Scope="Product category",
                Name=category["Product Line"],
            )[["Scope", "Name", "Revenue", "Quantity Sold", "Transactions"]],
        ],
        ignore_index=True,
    )
    insights = {
        "highest_revenue_branch": (
            {
                "label": str(branch.iloc[0]["Branch"]),
                "revenue": float(branch.iloc[0]["Revenue"]),
            }
            if not branch.empty
            else None
        ),
        "best_performing_category": (
            {
                "label": str(category.iloc[0]["Product Line"]),
                "revenue": float(category.iloc[0]["Revenue"]),
            }
            if not category.empty
            else None
        ),
        "most_popular_payment_method": (
            {
                "label": str(popular_payment.iloc[0]["Payment Method"]),
                "transactions": int(popular_payment.iloc[0]["Transactions"]),
            }
            if not popular_payment.empty
            else None
        ),
        "highest_revenue_month": (
            {
                "label": str(highest_month.iloc[0]["Month"]),
                "revenue": float(highest_month.iloc[0]["Revenue"]),
            }
            if not highest_month.empty
            else None
        ),
        "average_customer_rating": kpis["average_rating"],
    }

    return {
        "kpis": kpis,
        "insights": insights,
        "category": category,
        "branch": branch,
        "city": city,
        "gender": gender,
        "customer_type": customer_type,
        "payment_method": payment_method,
        "sales_comparison": sales_comparison,
        "monthly": monthly,
        "yearly": yearly,
        "daily": daily,
        "top_products": _group_sales(data, "Product Line").sort_values(
            ["Quantity Sold", "Product Line"],
            ascending=[False, True],
            kind="stable",
        ).head(10),
        "least_products": _group_sales(data, "Product Line").sort_values(
            ["Quantity Sold", "Product Line"],
            ascending=[True, True],
            kind="stable",
        ).head(10),
        "highest_revenue_category": (
            category.iloc[0]["Product Line"] if not category.empty else "No data"
        ),
    }


def create_static_charts(
    data: pd.DataFrame, output_dir: str | Path = DEFAULT_OUTPUT_DIR
) -> list[Path]:
    """Save monthly revenue and category revenue PNGs using Seaborn/Matplotlib."""
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    result = build_analysis(data)
    sns.set_theme(style="whitegrid", palette="deep")
    saved_paths: list[Path] = []

    monthly = result["monthly"]
    fig, axis = plt.subplots(figsize=(10, 5))
    if not monthly.empty:
        sns.lineplot(data=monthly, x="Month", y="Revenue", marker="o", ax=axis)
        axis.tick_params(axis="x", rotation=35)
    axis.set(title="Monthly Revenue", xlabel="Month", ylabel="Revenue")
    fig.tight_layout()
    monthly_path = destination / "monthly_revenue.png"
    fig.savefig(monthly_path, dpi=150)
    plt.close(fig)
    saved_paths.append(monthly_path)

    category = result["category"]
    fig, axis = plt.subplots(figsize=(10, 5))
    if not category.empty:
        sns.barplot(data=category, x="Revenue", y="Product Line", ax=axis)
    axis.set(title="Revenue by Product Line", xlabel="Revenue", ylabel="Product line")
    fig.tight_layout()
    category_path = destination / "category_revenue.png"
    fig.savefig(category_path, dpi=150)
    plt.close(fig)
    saved_paths.append(category_path)
    return saved_paths
