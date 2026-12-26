"""Evidence-based business summaries, trend alerts, and recommendations."""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from typing import Any

import numpy as np
import pandas as pd

DIMENSIONS = ["Branch", "Product Line", "Payment Method", "Customer Type", "Gender"]
SUMMARY_COLUMNS = ["Metric", "Value"]
TREND_COLUMNS = [
    "Area",
    "Name",
    "Trend",
    "Previous 3 months",
    "Latest 3 months",
    "Previous revenue",
    "Latest revenue",
    "Change (%)",
]
ALERT_COLUMNS = ["Priority", "Type", "Area", "Finding", "Evidence"]
RECOMMENDATION_COLUMNS = [
    "Priority",
    "Area",
    "Finding",
    "Recommendation",
    "Evidence",
]
PERFORMANCE_COLUMNS = [
    "Revenue",
    "Quantity Sold",
    "Transactions",
    "Average spend per transaction",
    "Average rating",
    "Transaction share (%)",
    "Revenue share (%)",
]


@dataclass
class BusinessRecommendationResult:
    """Data products used by the Smart Business Recommendations page."""

    status: str
    message: str
    summary: dict[str, Any]
    monthly_sales: pd.DataFrame
    yearly_sales: pd.DataFrame
    branch_performance: pd.DataFrame
    category_performance: pd.DataFrame
    top_categories: pd.DataFrame
    low_revenue_categories: pd.DataFrame
    customer_patterns: dict[str, pd.DataFrame]
    trends: pd.DataFrame
    trend_alerts: pd.DataFrame
    recommendations: pd.DataFrame


def _prepare_sales(data: pd.DataFrame) -> pd.DataFrame:
    required = {"Date", "Total"}
    missing = sorted(required.difference(data.columns))
    if missing:
        raise ValueError("Sales data is missing columns: " + ", ".join(missing))

    sales = data.copy()
    sales["Date"] = pd.to_datetime(
        sales["Date"], errors="coerce", format="mixed"
    ).dt.normalize()
    sales["Total"] = pd.to_numeric(sales["Total"], errors="coerce")
    sales = sales.dropna(subset=["Date", "Total"])
    sales = sales[np.isfinite(sales["Total"]) & (sales["Total"] >= 0)].copy()
    if "Quantity" not in sales:
        sales["Quantity"] = 0.0
    sales["Quantity"] = pd.to_numeric(sales["Quantity"], errors="coerce")
    sales["Quantity"] = sales["Quantity"].where(
        np.isfinite(sales["Quantity"]) & (sales["Quantity"] >= 0), 0
    ).fillna(0)

    for column in DIMENSIONS:
        if column not in sales:
            sales[column] = "Unknown"
        sales[column] = (
            sales[column]
            .astype("string")
            .str.strip()
            .replace("", pd.NA)
            .fillna("Unknown")
        )

    if "Rating" in sales:
        sales["Rating"] = pd.to_numeric(sales["Rating"], errors="coerce")
        sales["Rating"] = sales["Rating"].where(sales["Rating"].between(0, 10))
    else:
        sales["Rating"] = np.nan

    if "Invoice ID" in sales:
        invoice_ids = sales["Invoice ID"].astype("string")
        sales["_Transaction ID"] = [
            ("invoice", str(value))
            if not pd.isna(value) and str(value).strip()
            else ("row", position)
            for position, value in enumerate(invoice_ids)
        ]
    else:
        sales["_Transaction ID"] = [
            ("row", position) for position in range(len(sales))
        ]
    return sales.reset_index(drop=True)


def _empty_performance(dimension: str) -> pd.DataFrame:
    return pd.DataFrame(columns=[dimension, *PERFORMANCE_COLUMNS])


def _empty_category_ranking() -> pd.DataFrame:
    return pd.DataFrame(columns=["Rank", "Product Line", *PERFORMANCE_COLUMNS])


def _group_performance(data: pd.DataFrame, dimension: str) -> pd.DataFrame:
    if data.empty:
        return _empty_performance(dimension)
    result = (
        data.groupby(dimension, dropna=False, as_index=False)
        .agg(
            Revenue=("Total", "sum"),
            **{"Quantity Sold": ("Quantity", "sum")},
            Transactions=("_Transaction ID", "nunique"),
            **{"Average rating": ("Rating", "mean")},
        )
    )
    result["Average spend per transaction"] = (
        result["Revenue"] / result["Transactions"].replace(0, np.nan)
    )
    total_transactions = result["Transactions"].sum()
    result["Transaction share (%)"] = (
        result["Transactions"] / total_transactions * 100
        if total_transactions
        else 0.0
    )
    total_revenue = result["Revenue"].sum()
    result["Revenue share (%)"] = (
        result["Revenue"] / total_revenue * 100 if total_revenue else 0.0
    )
    return result.sort_values(
        ["Revenue", dimension],
        ascending=[False, True],
        kind="stable",
    ).reset_index(drop=True)


def _month_series(data: pd.DataFrame, month_index: pd.PeriodIndex) -> pd.Series:
    if data.empty:
        return pd.Series(0.0, index=month_index, dtype=float)
    observed = data.assign(_Month=data["Date"].dt.to_period("M")).groupby(
        "_Month"
    )["Total"].sum()
    return observed.reindex(month_index, fill_value=0.0).astype(float)


def _trend_record(
    area: str, name: str, monthly: pd.Series
) -> dict[str, Any]:
    if len(monthly) < 6:
        return {
            "Area": area,
            "Name": name,
            "Trend": "Insufficient history",
            "Previous 3 months": "",
            "Latest 3 months": "",
            "Previous revenue": np.nan,
            "Latest revenue": np.nan,
            "Change (%)": np.nan,
        }

    previous_period = monthly.iloc[-6:-3]
    recent_period = monthly.iloc[-3:]
    previous_revenue = float(previous_period.sum())
    recent_revenue = float(recent_period.sum())
    change_pct = (
        (recent_revenue - previous_revenue) / previous_revenue * 100
        if previous_revenue > 0
        else np.nan
    )
    if previous_revenue == 0:
        direction = "Increasing" if recent_revenue > 0 else "Stable"
    elif change_pct >= 10:
        direction = "Increasing"
    elif change_pct <= -10:
        direction = "Decreasing"
    else:
        direction = "Stable"
    return {
        "Area": area,
        "Name": name,
        "Trend": direction,
        "Previous 3 months": (
            f"{previous_period.index[0]} to {previous_period.index[-1]}"
        ),
        "Latest 3 months": f"{recent_period.index[0]} to {recent_period.index[-1]}",
        "Previous revenue": previous_revenue,
        "Latest revenue": recent_revenue,
        "Change (%)": change_pct,
    }


def _customer_mix_changes(
    data: pd.DataFrame, month_index: pd.PeriodIndex
) -> pd.DataFrame:
    columns = [
        "Customer Type",
        "Previous share (%)",
        "Latest share (%)",
        "Change (percentage points)",
    ]
    if len(month_index) < 6:
        return pd.DataFrame(columns=columns)

    months = month_index[-6:]
    previous_months = months[:3]
    latest_months = months[3:]
    window_data = data.assign(_Month=data["Date"].dt.to_period("M"))
    categories = sorted(data["Customer Type"].unique().tolist())
    rows = []
    for category in categories:
        shares: list[float] = []
        for selected_months in (previous_months, latest_months):
            part = window_data[
                window_data["_Month"].isin(selected_months)
                & (window_data["Customer Type"] == category)
            ]
            denominator = window_data[
                window_data["_Month"].isin(selected_months)
            ]["_Transaction ID"].nunique()
            share = (
                part["_Transaction ID"].nunique() / denominator * 100
                if denominator
                else 0.0
            )
            shares.append(float(share))
        rows.append(
            {
                "Customer Type": category,
                "Previous share (%)": shares[0],
                "Latest share (%)": shares[1],
                "Change (percentage points)": shares[1] - shares[0],
            }
        )
    return pd.DataFrame(rows, columns=columns)


def _unusual_month_alerts(monthly_series: pd.Series) -> list[dict[str, str]]:
    alerts = []
    for position in range(3, len(monthly_series)):
        previous_average = float(monthly_series.iloc[position - 3 : position].mean())
        month_revenue = float(monthly_series.iloc[position])
        month = str(monthly_series.index[position])
        if previous_average == 0:
            if month_revenue <= 0:
                continue
            change_text = "increased from no recorded sales"
        else:
            change_pct = (month_revenue - previous_average) / previous_average * 100
            if abs(change_pct) < 50:
                continue
            change_text = f"{change_pct:+.1f}% versus the previous 3-month average"
        alerts.append(
            {
                "month": month,
                "finding": f"{month} sales changed unusually ({change_text}).",
                "evidence": (
                    f"{month} revenue: {month_revenue:,.2f}; previous 3-month "
                    f"average: {previous_average:,.2f} source units. "
                    "Alert threshold: 50%."
                ),
            }
        )
    return alerts


def _empty_result(message: str) -> BusinessRecommendationResult:
    empty_monthly = pd.DataFrame(columns=["Month", "Revenue", "Growth (%)"])
    empty_yearly = pd.DataFrame(
        columns=["Year", "Revenue", "Quantity Sold", "Transactions"]
    )
    empty_trend = pd.DataFrame(columns=TREND_COLUMNS)
    empty_alerts = pd.DataFrame(columns=ALERT_COLUMNS)
    empty_recommendations = pd.DataFrame(columns=RECOMMENDATION_COLUMNS)
    summary = {
        "total_revenue": 0.0,
        "transaction_count": 0,
        "average_transaction_revenue": 0.0,
        "average_customer_rating": None,
        "highest_revenue_branch": None,
        "lowest_revenue_branch": None,
        "best_performing_category": None,
        "lowest_performing_category": None,
        "highest_sales_month": None,
        "lowest_sales_month": None,
        "most_popular_payment_method": None,
        "latest_month_growth_pct": None,
    }
    return BusinessRecommendationResult(
        status="empty",
        message=message,
        summary=summary,
        monthly_sales=empty_monthly,
        yearly_sales=empty_yearly,
        branch_performance=_empty_performance("Branch"),
        category_performance=_empty_performance("Product Line"),
        top_categories=_empty_category_ranking(),
        low_revenue_categories=_empty_performance("Product Line"),
        customer_patterns={
            **{
                name: _empty_performance(name)
                for name in ("Customer Type", "Gender", "Payment Method")
            },
            "Customer mix changes": pd.DataFrame(
                columns=[
                    "Customer Type",
                    "Previous share (%)",
                    "Latest share (%)",
                    "Change (percentage points)",
                ]
            ),
        },
        trends=empty_trend,
        trend_alerts=empty_alerts,
        recommendations=empty_recommendations,
    )


def analyze_business_recommendations(
    data: pd.DataFrame,
) -> BusinessRecommendationResult:
    """Analyze the current filtered sales and return evidence-backed actions."""
    sales = _prepare_sales(data)
    if sales.empty:
        return _empty_result("No valid sales rows match the active filters.")

    first_month = sales["Date"].min().to_period("M")
    last_month = sales["Date"].max().to_period("M")
    month_index = pd.period_range(first_month, last_month, freq="M")
    monthly_series = _month_series(sales, month_index)
    previous_month_revenue = monthly_series.shift(1)
    monthly_growth = (
        monthly_series.div(previous_month_revenue.where(previous_month_revenue > 0))
        .sub(1)
        .mul(100)
    )
    monthly_sales = pd.DataFrame(
        {
            "Month": month_index.to_timestamp(),
            "Revenue": monthly_series.to_numpy(),
            "Growth (%)": monthly_growth.to_numpy(),
        }
    )
    yearly_sales = (
        sales.assign(Year=sales["Date"].dt.year)
        .groupby("Year", as_index=False)
        .agg(
            Revenue=("Total", "sum"),
            **{
                "Quantity Sold": ("Quantity", "sum"),
                "Transactions": ("_Transaction ID", "nunique"),
            },
        )
        .sort_values("Year")
        .reset_index(drop=True)
    )

    branch_performance = _group_performance(sales, "Branch")
    category_performance = _group_performance(sales, "Product Line")
    top_categories = (
        category_performance.sort_values(
            ["Quantity Sold", "Product Line"],
            ascending=[False, True],
            kind="stable",
        )
        .head(10)
        .reset_index(drop=True)
    )
    top_categories.insert(0, "Rank", range(1, len(top_categories) + 1))
    low_revenue_categories = (
        category_performance.sort_values(
            ["Revenue", "Product Line"],
            ascending=[True, True],
            kind="stable",
        )
        .head(3)
        .reset_index(drop=True)
        if len(category_performance) > 1
        else _empty_performance("Product Line")
    )
    customer_patterns = {
        dimension: _group_performance(sales, dimension)
        for dimension in ("Customer Type", "Gender", "Payment Method")
    }

    total_revenue = float(sales["Total"].sum())
    transaction_count = int(sales["_Transaction ID"].nunique())
    average_rating = (
        float(sales["Rating"].mean()) if sales["Rating"].notna().any() else None
    )

    def ranked_value(table: pd.DataFrame, column: str, highest: bool) -> dict[str, Any] | None:
        if table.empty:
            return None
        row = table.iloc[0] if highest else table.iloc[-1]
        return {
            "label": str(row[column]),
            "revenue": float(row["Revenue"]),
        }

    monthly_ranked = monthly_sales.sort_values(
        ["Revenue", "Month"], ascending=[False, True], kind="stable"
    )
    payment_table = customer_patterns["Payment Method"].sort_values(
        ["Transactions", "Payment Method"],
        ascending=[False, True],
        kind="stable",
    )
    summary = {
        "total_revenue": total_revenue,
        "transaction_count": transaction_count,
        "average_transaction_revenue": (
            total_revenue / transaction_count if transaction_count else 0.0
        ),
        "average_customer_rating": average_rating,
        "highest_revenue_branch": ranked_value(
            branch_performance, "Branch", highest=True
        ),
        "lowest_revenue_branch": ranked_value(
            branch_performance, "Branch", highest=False
        ),
        "best_performing_category": ranked_value(
            category_performance, "Product Line", highest=True
        ),
        "lowest_performing_category": ranked_value(
            category_performance, "Product Line", highest=False
        ),
        "highest_sales_month": (
            {
                "label": pd.Timestamp(monthly_ranked.iloc[0]["Month"]).strftime(
                    "%Y-%m"
                ),
                "revenue": float(monthly_ranked.iloc[0]["Revenue"]),
            }
            if not monthly_ranked.empty
            else None
        ),
        "lowest_sales_month": (
            {
                "label": pd.Timestamp(monthly_ranked.iloc[-1]["Month"]).strftime(
                    "%Y-%m"
                ),
                "revenue": float(monthly_ranked.iloc[-1]["Revenue"]),
            }
            if not monthly_ranked.empty
            else None
        ),
        "most_popular_payment_method": (
            {
                "label": str(payment_table.iloc[0]["Payment Method"]),
                "transactions": int(payment_table.iloc[0]["Transactions"]),
            }
            if not payment_table.empty
            else None
        ),
        "latest_month_growth_pct": (
            float(monthly_growth.iloc[-1])
            if len(monthly_growth) and pd.notna(monthly_growth.iloc[-1])
            else None
        ),
    }

    trend_rows = [
        _trend_record("Overall", "All filtered sales", monthly_series)
    ]
    for dimension, area in (
        ("Branch", "Branch"),
        ("Product Line", "Product category"),
    ):
        for name, group in sales.groupby(dimension, sort=True):
            trend_rows.append(
                _trend_record(
                    area,
                    str(name),
                    _month_series(group, month_index),
                )
            )
    trends = pd.DataFrame(trend_rows, columns=TREND_COLUMNS)

    alerts: list[dict[str, str]] = []
    recommendations: list[dict[str, str]] = []

    def recommend(
        priority: str,
        area: str,
        finding: str,
        action: str,
        evidence: str,
    ) -> None:
        recommendations.append(
            {
                "Priority": priority,
                "Area": area,
                "Finding": finding,
                "Recommendation": action,
                "Evidence": evidence,
            }
        )

    for area, table, dimension in (
        ("Branch", branch_performance, "Branch"),
        ("Product category", category_performance, "Product Line"),
    ):
        if len(table) < 2:
            continue
        lowest = table.sort_values(
            ["Revenue", dimension],
            ascending=[True, True],
            kind="stable",
        ).iloc[0]
        highest = table.sort_values(
            ["Revenue", dimension],
            ascending=[False, True],
            kind="stable",
        ).iloc[0]
        alerts.append(
            {
                "Priority": "Medium",
                "Type": "Low relative sales",
                "Area": area,
                "Finding": (
                    f"{lowest[dimension]} has the lowest revenue among the "
                    f"selected {area.lower()} groups."
                ),
                "Evidence": (
                    f"{lowest[dimension]}: {lowest['Revenue']:,.2f}; highest "
                    f"{area.lower()} {highest[dimension]}: "
                    f"{highest['Revenue']:,.2f} source units in the selected "
                    "period. This is a relative ranking, not an absolute "
                    "sales threshold."
                ),
            }
        )

    for trend in trend_rows:
        if trend["Trend"] != "Decreasing":
            continue
        pct = float(trend["Change (%)"])
        priority = "High" if pct <= -20 else "Medium"
        evidence = (
            f"{trend['Previous 3 months']} revenue {trend['Previous revenue']:,.2f}; "
            f"{trend['Latest 3 months']} revenue {trend['Latest revenue']:,.2f} "
            f"({pct:.1f}%)."
        )
        alerts.append(
            {
                "Priority": priority,
                "Type": "Declining trend",
                "Area": str(trend["Area"]),
                "Finding": f"{trend['Name']} revenue is declining.",
                "Evidence": evidence,
            }
        )
        action = (
            "Review recent operating changes, sales mix, and local demand; "
            "the trend shows a decline but does not identify its cause."
        )
        recommend(
            priority,
            str(trend["Area"]),
            f"{trend['Name']} revenue declined by {abs(pct):.1f}%.",
            action,
            evidence,
        )

    overall_trend = trend_rows[0]
    if overall_trend["Trend"] == "Increasing":
        pct = overall_trend["Change (%)"]
        evidence = (
            f"Latest 3 months: {overall_trend['Latest revenue']:,.2f}; "
            f"previous 3 months: {overall_trend['Previous revenue']:,.2f} "
            f"source units."
        )
        if pd.notna(pct):
            evidence += f" Change: {pct:.1f}%."
        alerts.append(
            {
                "Priority": "Positive",
                "Type": "Increasing trend",
                "Area": "Overall",
                "Finding": "Filtered sales are increasing.",
                "Evidence": evidence,
            }
        )
        recommend(
            "Low",
            "Overall sales",
            "Revenue increased across the latest 3-month period.",
            "Maintain availability and continue monitoring the trend before "
            "making larger inventory or staffing changes.",
            evidence,
        )

    for unusual in _unusual_month_alerts(monthly_series):
        alerts.append(
            {
                "Priority": "High",
                "Type": "Unusual monthly change",
                "Area": "Overall",
                "Finding": unusual["finding"],
                "Evidence": unusual["evidence"],
            }
        )
        recommend(
            "High",
            "Overall sales",
            unusual["finding"],
            "Check the underlying transactions, promotions, closures, and "
            "inventory records for that month before taking action.",
            unusual["evidence"],
        )

    if len(branch_performance) >= 2:
        low_branch = summary["lowest_revenue_branch"]
        high_branch = summary["highest_revenue_branch"]
        if low_branch["label"] != high_branch["label"]:
            evidence = (
                f"{low_branch['label']}: {low_branch['revenue']:,.2f}; "
                f"highest branch {high_branch['label']}: "
                f"{high_branch['revenue']:,.2f} source units in the selected period."
            )
            recommend(
                "Medium",
                "Branch",
                f"{low_branch['label']} has the lowest revenue in the selected period.",
                "Review this branch's sales mix and operating context against "
                "the higher-revenue branches; revenue alone does not establish profitability.",
                evidence,
            )

    if len(category_performance) >= 2:
        low_category = summary["lowest_performing_category"]
        best_category = summary["best_performing_category"]
        if low_category["label"] != best_category["label"]:
            evidence = (
                f"{low_category['label']}: {low_category['revenue']:,.2f}; "
                f"highest category {best_category['label']}: "
                f"{best_category['revenue']:,.2f} source units in the selected period."
            )
            recommend(
                "Medium",
                "Product category",
                f"{low_category['label']} has the lowest category revenue.",
                "Review its sales trend and stock decisions before changing "
                "assortment or promotions.",
                evidence,
            )
        recommend(
            "Low",
            "Product category",
            f"{best_category['label']} is the highest-revenue category.",
            "Monitor availability and compare its sales pattern across branches "
            "to identify practices worth investigating.",
            f"Revenue: {best_category['revenue']:,.2f} source units.",
        )

    customer_mix = _customer_mix_changes(sales, month_index)
    for _, shift in customer_mix.iterrows():
        change = float(shift["Change (percentage points)"])
        if abs(change) < 10:
            continue
        evidence = (
            f"{shift['Customer Type']} transaction share changed from "
            f"{shift['Previous share (%)']:.1f}% to "
            f"{shift['Latest share (%)']:.1f}% across the compared 3-month periods "
            f"({change:+.1f} percentage points)."
        )
        priority = "High" if abs(change) >= 20 else "Medium"
        alerts.append(
            {
                "Priority": priority,
                "Type": "Customer mix change",
                "Area": "Customer type",
                "Finding": f"{shift['Customer Type']} share changed materially.",
                "Evidence": evidence,
            }
        )
        recommend(
            priority,
            "Customer purchasing pattern",
            f"{shift['Customer Type']} customer share shifted by "
            f"{abs(change):.1f} percentage points.",
            "Investigate the timing and sales mix behind the change; the data "
            "shows a shift but not its cause.",
            evidence,
        )

    if average_rating is not None and average_rating < 6.5:
        recommend(
            "High" if average_rating < 5.5 else "Medium",
            "Customer experience",
            f"Average rating is {average_rating:.2f} out of 10.",
            "Review customer feedback and transaction context to identify "
            "service or product issues.",
            f"Mean rating across {sales['Rating'].notna().sum():,} valid ratings.",
        )

    priority_order = {"High": 0, "Medium": 1, "Low": 2}
    recommendations_frame = pd.DataFrame(
        recommendations, columns=RECOMMENDATION_COLUMNS
    )
    if not recommendations_frame.empty:
        recommendations_frame["_priority"] = recommendations_frame[
            "Priority"
        ].map(priority_order)
        recommendations_frame = recommendations_frame.sort_values(
            ["_priority", "Area", "Finding"],
            kind="stable",
        ).drop(columns="_priority").reset_index(drop=True)

    alerts_frame = pd.DataFrame(alerts, columns=ALERT_COLUMNS)
    if not alerts_frame.empty:
        alerts_frame["_priority"] = alerts_frame["Priority"].map(
            {"High": 0, "Medium": 1, "Positive": 2}
        )
        alerts_frame = alerts_frame.sort_values(
            ["_priority", "Area", "Finding"],
            kind="stable",
        ).drop(columns="_priority").reset_index(drop=True)

    message = (
        "Analysis uses only valid rows in the currently filtered dataset. "
        "Revenue ranking is not a measure of profit."
    )
    return BusinessRecommendationResult(
        status="ready",
        message=message,
        summary=summary,
        monthly_sales=monthly_sales,
        yearly_sales=yearly_sales,
        branch_performance=branch_performance,
        category_performance=category_performance,
        top_categories=top_categories,
        low_revenue_categories=low_revenue_categories,
        customer_patterns={
            **customer_patterns,
            "Customer mix changes": customer_mix,
        },
        trends=trends,
        trend_alerts=alerts_frame,
        recommendations=recommendations_frame,
    )


def build_recommendation_export(
    result: BusinessRecommendationResult,
) -> dict[str, pd.DataFrame]:
    """Create Excel worksheet tables for the current recommendation result."""
    summary_rows = [
        {"Metric": "Total revenue (source units)", "Value": result.summary["total_revenue"]},
        {"Metric": "Transactions", "Value": result.summary["transaction_count"]},
        {
            "Metric": "Average revenue per transaction (source units)",
            "Value": result.summary["average_transaction_revenue"],
        },
        {
            "Metric": "Average customer rating",
            "Value": result.summary["average_customer_rating"],
        },
    ]
    for label, key in (
        ("Highest-revenue branch", "highest_revenue_branch"),
        ("Lowest-revenue branch", "lowest_revenue_branch"),
        ("Best-performing category", "best_performing_category"),
        ("Lowest-performing category", "lowest_performing_category"),
        ("Highest-sales month", "highest_sales_month"),
        ("Lowest-sales month", "lowest_sales_month"),
        ("Most popular payment method", "most_popular_payment_method"),
    ):
        value = result.summary[key]
        summary_rows.append(
            {
                "Metric": label,
                "Value": value["label"] if value else "No data",
            }
        )
    summary_rows.append(
        {
            "Metric": "Latest month-over-month revenue growth (%)",
            "Value": result.summary["latest_month_growth_pct"],
        }
    )
    return {
        "Summary": pd.DataFrame(summary_rows, columns=SUMMARY_COLUMNS),
        "Trend analysis": result.trends.copy(),
        "Trend alerts": result.trend_alerts.copy(),
        "Monthly sales": result.monthly_sales.copy(),
        "Yearly sales": result.yearly_sales.copy(),
        "Branches": result.branch_performance.copy(),
        "Categories": result.category_performance.copy(),
        "Best-selling categories": result.top_categories.copy(),
        "Low-revenue categories": result.low_revenue_categories.copy(),
        "Customer types": result.customer_patterns["Customer Type"].copy(),
        "Gender": result.customer_patterns["Gender"].copy(),
        "Payments": result.customer_patterns["Payment Method"].copy(),
        "Customer mix": result.customer_patterns["Customer mix changes"].copy(),
        "Recommendations": result.recommendations.copy(),
    }


def build_business_csv_report(
    result: BusinessRecommendationResult,
) -> pd.DataFrame:
    """Combine the current filtered report tables into a section-labeled CSV."""
    sections = build_recommendation_export(result)
    frames = [
        table.assign(Section=section)
        for section, table in sections.items()
    ]
    return pd.concat(frames, ignore_index=True, sort=False)


def build_business_pdf_report(result: BusinessRecommendationResult) -> bytes:
    """Render a concise multi-page PDF report from the current analysis."""
    from matplotlib.backends.backend_pdf import PdfPages
    import matplotlib.pyplot as plt

    output = BytesIO()
    navy = "#17233c"
    blue = "#3157a4"
    purple = "#7458d6"
    muted = "#64748b"
    line = "#e4e9f3"

    with PdfPages(output) as pdf:
        monthly = result.monthly_sales
        start_month = (
            pd.Timestamp(monthly["Month"].min()).strftime("%b %Y")
            if not monthly.empty
            else "No data"
        )
        end_month = (
            pd.Timestamp(monthly["Month"].max()).strftime("%b %Y")
            if not monthly.empty
            else "No data"
        )

        figure = plt.figure(figsize=(11.7, 8.3), facecolor="white")
        figure.text(
            0.07, 0.92, "SUPERMARKET BUSINESS INTELLIGENCE",
            color=blue, fontsize=9, weight="bold",
        )
        figure.text(
            0.07, 0.86, "AI Business Report",
            color=navy, fontsize=25, weight="bold",
        )
        figure.text(
            0.07,
            0.81,
            f"Filtered period: {start_month} - {end_month}  |  "
            "Revenue in source units; currency not specified",
            color=muted,
            fontsize=10,
        )

        growth = result.summary["latest_month_growth_pct"]
        metrics = [
            ("Filtered revenue", f"{result.summary['total_revenue']:,.2f}"),
            ("Transactions", f"{result.summary['transaction_count']:,}"),
            ("Latest monthly growth", f"{growth:+.1f}%" if growth is not None else "N/A"),
        ]
        for index, (label, value) in enumerate(metrics):
            axis = figure.add_axes([0.07 + index * 0.30, 0.68, 0.27, 0.09])
            axis.set_facecolor("#f3f6fc")
            axis.set_xticks([])
            axis.set_yticks([])
            for spine in axis.spines.values():
                spine.set_color(line)
            axis.text(
                0.06, 0.66, label, color=muted, fontsize=9,
                transform=axis.transAxes,
            )
            axis.text(
                0.06, 0.15, value, color=navy, fontsize=17, weight="bold",
                transform=axis.transAxes,
            )

        chart_axis = figure.add_axes([0.09, 0.34, 0.82, 0.26])
        if not monthly.empty:
            chart_axis.plot(
                pd.to_datetime(monthly["Month"]),
                monthly["Revenue"],
                color=blue,
                linewidth=2.5,
                marker="o",
            )
            chart_axis.set_ylabel("Revenue (source units)", color=muted)
            chart_axis.tick_params(axis="x", rotation=30, labelcolor=muted)
            chart_axis.tick_params(axis="y", labelcolor=muted)
            chart_axis.grid(axis="y", color=line, linewidth=0.8)
            chart_axis.spines[["top", "right"]].set_visible(False)
            chart_axis.spines[["left", "bottom"]].set_color(line)
        else:
            chart_axis.text(
                0.5, 0.5, "No monthly sales data",
                ha="center", va="center", color=muted,
            )
            chart_axis.set_axis_off()
        chart_axis.set_title(
            "Monthly revenue", loc="left", color=navy, fontsize=13, weight="bold"
        )

        takeaways = [
            ("Top branch", result.summary["highest_revenue_branch"]),
            ("Lowest-revenue branch", result.summary["lowest_revenue_branch"]),
            ("Top category", result.summary["best_performing_category"]),
            ("Lowest-revenue category", result.summary["lowest_performing_category"]),
            ("Most popular payment", result.summary["most_popular_payment_method"]),
        ]
        takeaway_lines = []
        for label, item in takeaways:
            if item:
                measure = (
                    f"{item['transactions']:,} transactions"
                    if "transactions" in item
                    else f"{item['revenue']:,.2f} source units"
                )
                takeaway_lines.append(f"- {label}: {item['label']} ({measure})")
            else:
                takeaway_lines.append(f"- {label}: No data")
        figure.text(
            0.09, 0.25, "\n".join(takeaway_lines),
            color=navy, fontsize=10, linespacing=1.6, va="top",
        )
        figure.text(
            0.07,
            0.06,
            "Recommendations are rule-based and use only valid rows remaining "
            "after dashboard filters. Revenue is not profit; investigate context "
            "before acting.",
            color=muted,
            fontsize=8,
            wrap=True,
        )
        pdf.savefig(figure, bbox_inches="tight")
        plt.close(figure)

        figure, axes = plt.subplots(
            3,
            1,
            figsize=(11.7, 8.3),
            facecolor="white",
            gridspec_kw={"height_ratios": [1, 4, 1]},
        )
        figure.suptitle(
            "Branch and product-category performance",
            x=0.07, y=0.98, ha="left", color=navy, fontsize=19, weight="bold",
        )

        def draw_table(
            axis: Any,
            data: pd.DataFrame,
            columns: list[str],
            headers: list[str],
            title: str,
            formatters: list[Any],
        ) -> None:
            axis.axis("off")
            axis.set_title(title, loc="left", color=navy, fontsize=11, weight="bold")
            if data.empty:
                axis.text(0, 0.4, "No matching records", color=muted)
                return
            cells = [
                [formatter(row[column]) for column, formatter in zip(columns, formatters)]
                for _, row in data.iterrows()
            ]
            table = axis.table(
                cellText=cells,
                colLabels=headers,
                cellLoc="left",
                colLoc="left",
                loc="center",
            )
            table.auto_set_font_size(False)
            table.set_fontsize(8)
            table.scale(1, 1.15)
            for (row_index, _), cell in table.get_celld().items():
                if row_index == 0:
                    cell.set_facecolor("#eef2fb")
                    cell.set_text_props(color=navy, weight="bold")
                else:
                    cell.set_facecolor("white" if row_index % 2 else "#f8f9fd")
                cell.set_edgecolor(line)

        draw_table(
            axes[0],
            result.branch_performance,
            ["Branch", "Revenue", "Quantity Sold", "Transactions"],
            ["Branch", "Revenue", "Units sold", "Transactions"],
            "Branch performance",
            [str, lambda value: f"{value:,.2f}", lambda value: f"{value:,.0f}",
             lambda value: f"{value:,.0f}"],
        )
        draw_table(
            axes[1],
            result.top_categories,
            ["Rank", "Product Line", "Quantity Sold", "Revenue"],
            ["Rank", "Product category", "Units sold", "Revenue"],
            "Best-selling categories (ranked by units sold; available categories only)",
            [lambda value: f"{int(value)}", str, lambda value: f"{value:,.0f}",
             lambda value: f"{value:,.2f}"],
        )
        draw_table(
            axes[2],
            result.low_revenue_categories,
            ["Product Line", "Revenue", "Quantity Sold"],
            ["Product category", "Revenue", "Units sold"],
            "Lowest-revenue categories (relative to the filtered categories)",
            [str, lambda value: f"{value:,.2f}", lambda value: f"{value:,.0f}"],
        )
        figure.tight_layout(rect=(0.04, 0.03, 0.96, 0.94))
        pdf.savefig(figure, bbox_inches="tight")
        plt.close(figure)

        figure, axis = plt.subplots(figsize=(11.7, 8.3), facecolor="white")
        figure.suptitle(
            "Monthly revenue and growth",
            x=0.07, y=0.97, ha="left", color=navy, fontsize=19, weight="bold",
        )
        growth_table = monthly.copy()
        if not growth_table.empty:
            growth_table["Month"] = pd.to_datetime(growth_table["Month"]).dt.strftime(
                "%Y-%m"
            )
        draw_table(
            axis,
            growth_table,
            ["Month", "Revenue", "Growth (%)"],
            ["Month", "Revenue", "Month-over-month growth"],
            "Filtered monthly sales",
            [str, lambda value: f"{value:,.2f}",
             lambda value: f"{value:+.1f}%" if pd.notna(value) else "N/A"],
        )
        figure.text(
            0.07, 0.05,
            "Growth compares each month with the immediately preceding calendar "
            "month. A zero or missing prior month has undefined percentage growth.",
            color=muted, fontsize=8,
        )
        figure.tight_layout(rect=(0.04, 0.08, 0.96, 0.93))
        pdf.savefig(figure, bbox_inches="tight")
        plt.close(figure)

        figure, axis = plt.subplots(figsize=(11.7, 8.3), facecolor="white")
        figure.suptitle(
            "Yearly sales report",
            x=0.07, y=0.97, ha="left", color=navy, fontsize=19, weight="bold",
        )
        draw_table(
            axis,
            result.yearly_sales,
            ["Year", "Revenue", "Quantity Sold", "Transactions"],
            ["Year", "Revenue", "Units sold", "Transactions"],
            "Filtered annual sales totals",
            [
                lambda value: f"{int(value)}",
                lambda value: f"{value:,.2f}",
                lambda value: f"{value:,.0f}",
                lambda value: f"{value:,.0f}",
            ],
        )
        figure.text(
            0.07, 0.05,
            "Annual totals include only the records remaining after dashboard filters.",
            color=muted, fontsize=8,
        )
        figure.tight_layout(rect=(0.04, 0.08, 0.96, 0.93))
        pdf.savefig(figure, bbox_inches="tight")
        plt.close(figure)

        figure, axis = plt.subplots(figsize=(11.7, 8.3), facecolor="white")
        figure.suptitle(
            "Low-sales and unusual-pattern alerts",
            x=0.07, y=0.97, ha="left", color=navy, fontsize=19, weight="bold",
        )
        draw_table(
            axis,
            result.trend_alerts.head(15),
            ["Priority", "Type", "Area", "Finding", "Evidence"],
            ["Priority", "Alert", "Area", "Finding", "Evidence"],
            "Sales alerts (first 15)",
            [str, str, str, str, str],
        )
        if result.trend_alerts.empty:
            axis.text(
                0, 0.25, "No alerts met the stated evidence rules.",
                color=muted,
            )
        figure.tight_layout(rect=(0.04, 0.03, 0.96, 0.93))
        pdf.savefig(figure, bbox_inches="tight")
        plt.close(figure)

        recommendations = result.recommendations
        chunks = [
            recommendations.iloc[index : index + 5]
            for index in range(0, len(recommendations), 5)
        ] or [recommendations]
        for page_number, chunk in enumerate(chunks, start=1):
            figure = plt.figure(figsize=(11.7, 8.3), facecolor="white")
            figure.text(
                0.07, 0.93, "ACTION PLAN", color=purple, fontsize=9, weight="bold"
            )
            figure.text(
                0.07, 0.87, "Evidence-based recommendations",
                color=navy, fontsize=20, weight="bold",
            )
            y = 0.79
            if chunk.empty:
                figure.text(
                    0.08,
                    y,
                    "No recommendations met the current evidence rules. "
                    "This does not mean every aspect of performance is optimal.",
                    color=muted,
                    fontsize=11,
                    wrap=True,
                )
            else:
                for _, recommendation in chunk.iterrows():
                    figure.text(
                        0.08,
                        y,
                        f"{recommendation['Priority']} priority | "
                        f"{recommendation['Area']}",
                        color=(
                            purple
                            if recommendation["Priority"] in ("Low", "Positive")
                            else blue
                        ),
                        fontsize=9,
                        weight="bold",
                    )
                    figure.text(
                        0.08, y - 0.035, str(recommendation["Finding"]),
                        color=navy, fontsize=11, weight="bold", wrap=True,
                    )
                    figure.text(
                        0.08, y - 0.075, str(recommendation["Recommendation"]),
                        color=navy, fontsize=9, wrap=True,
                    )
                    figure.text(
                        0.08, y - 0.115,
                        f"Evidence: {recommendation['Evidence']}",
                        color=muted, fontsize=8, wrap=True,
                    )
                    y -= 0.15
            figure.text(
                0.07, 0.04,
                f"Action plan page {page_number} | Validate context before acting.",
                color=muted, fontsize=8,
            )
            pdf.savefig(figure, bbox_inches="tight")
            plt.close(figure)

    return output.getvalue()
