"""Assumption-based revenue simulations for the filtered supermarket sales."""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
import math
from typing import Any, Literal

import numpy as np
import pandas as pd

SimulationStatus = Literal["ready", "empty", "unavailable"]
SCENARIO_COLUMNS = [
    "Scenario",
    "Volume assumption (%)",
    "Actual revenue",
    "Simulated revenue",
    "Revenue change",
    "Revenue change (%)",
]
GROUP_COLUMNS = [
    "Group",
    "Actual revenue",
    "Lower-volume simulated revenue",
    "Lower-volume change",
    "Higher-volume simulated revenue",
    "Higher-volume change",
]


@dataclass(frozen=True)
class WhatIfAssumptions:
    """User-supplied price, discount, category, and volume assumptions."""

    unit_price_change_pct: float = 0.0
    discount_pct: float = 0.0
    downside_volume_change_pct: float = -10.0
    upside_volume_change_pct: float = 10.0
    product_line: str | None = None


@dataclass
class WhatIfSimulationResult:
    """Actual-versus-simulated revenue and report content."""

    status: SimulationStatus
    message: str
    assumptions: dict[str, Any]
    scenarios: pd.DataFrame
    branches: pd.DataFrame
    categories: pd.DataFrame
    suggestions: list[str]


def _assumption_values(assumptions: WhatIfAssumptions) -> dict[str, Any]:
    price_change = float(assumptions.unit_price_change_pct)
    discount = float(assumptions.discount_pct)
    downside = float(assumptions.downside_volume_change_pct)
    upside = float(assumptions.upside_volume_change_pct)
    values = (price_change, discount, downside, upside)
    if not all(math.isfinite(value) for value in values):
        raise ValueError("Simulation assumptions must be finite numbers.")
    if price_change <= -100:
        raise ValueError("Unit price change must be greater than -100%.")
    if not 0 <= discount < 100:
        raise ValueError("Discount must be between 0% and 100%.")
    if not -100 <= downside <= 0:
        raise ValueError("Lower-volume change must be between -100% and 0%.")
    if upside < 0:
        raise ValueError("Higher-volume change cannot be negative.")
    if downside > upside:
        raise ValueError("Lower-volume change must not exceed higher-volume change.")

    price_factor = (1 + price_change / 100) * (1 - discount / 100)
    return {
        "product_category": assumptions.product_line or "All categories",
        "unit_price_change_pct": price_change,
        "discount_pct": discount,
        "net_unit_price_change_pct": (price_factor - 1) * 100,
        "lower_volume_change_pct": downside,
        "higher_volume_change_pct": upside,
        "profit_estimate": "Not calculated: no cost data in the source dataset.",
    }


def _empty_result(
    status: SimulationStatus,
    message: str,
    assumptions: dict[str, Any],
) -> WhatIfSimulationResult:
    return WhatIfSimulationResult(
        status=status,
        message=message,
        assumptions=assumptions,
        scenarios=pd.DataFrame(columns=SCENARIO_COLUMNS),
        branches=pd.DataFrame(columns=GROUP_COLUMNS),
        categories=pd.DataFrame(columns=GROUP_COLUMNS),
        suggestions=[],
    )


def _revenue_change(actual: float, simulated: float) -> tuple[float, float | None]:
    change = simulated - actual
    change_pct = change / actual * 100 if actual > 0 else None
    return change, change_pct


def _scenario_revenue(
    sales: pd.DataFrame,
    selected_rows: pd.Series,
    price_factor: float,
    volume_change_pct: float,
) -> pd.Series:
    simulated = sales["Total"].astype(float).copy()
    volume_factor = 1 + volume_change_pct / 100
    simulated.loc[selected_rows] = (
        simulated.loc[selected_rows] * price_factor * volume_factor
    )
    return simulated


def _group_comparison(
    sales: pd.DataFrame,
    group_column: str,
    lower_revenue: pd.Series,
    higher_revenue: pd.Series,
) -> pd.DataFrame:
    rows = []
    for label, group in sales.groupby(group_column, dropna=False, sort=True):
        indexes = group.index
        actual = float(group["Total"].sum())
        lower = float(lower_revenue.loc[indexes].sum())
        higher = float(higher_revenue.loc[indexes].sum())
        rows.append(
            {
                "Group": str(label),
                "Actual revenue": actual,
                "Lower-volume simulated revenue": lower,
                "Lower-volume change": lower - actual,
                "Higher-volume simulated revenue": higher,
                "Higher-volume change": higher - actual,
            }
        )
    return pd.DataFrame(rows, columns=GROUP_COLUMNS)


def _suggestions(
    scenarios: pd.DataFrame, assumptions: dict[str, Any]
) -> list[str]:
    lower = scenarios.loc[scenarios["Scenario"] == "Lower-volume assumption"].iloc[0]
    higher = scenarios.loc[scenarios["Scenario"] == "Higher-volume assumption"].iloc[0]
    suggestions = [
        "Treat the volume changes as manual assumptions, not predicted demand: "
        "the CSV has no price-elasticity or causal promotion data."
    ]
    net_change = assumptions["net_unit_price_change_pct"]
    if net_change < 0:
        suggestions.append(
            f"The selected price and discount settings reduce the target's "
            f"effective unit price by {abs(net_change):.1f}%; test a limited "
            "promotion and compare measured sales before expanding it."
        )
    elif net_change > 0:
        suggestions.append(
            f"The selected price and discount settings raise the target's "
            f"effective unit price by {net_change:.1f}%; monitor actual units "
            "sold before treating the revenue estimate as achievable."
        )
    if higher["Revenue change"] > 0:
        suggestions.append(
            f"Under the higher-volume assumption, estimated revenue is "
            f"{higher['Revenue change']:,.2f} source units above the actual "
            "filtered baseline; verify stock and operating capacity before scaling."
        )
    elif higher["Revenue change"] < 0:
        suggestions.append(
            "Even the higher-volume assumption produces lower estimated revenue "
            "than the baseline; review the price, discount, and volume assumptions."
        )
    else:
        suggestions.append(
            "The higher-volume case is revenue-neutral against the filtered "
            "baseline; validate the assumed volume response with observed results."
        )
    if lower["Revenue change"] < 0:
        suggestions.append(
            f"The lower-volume case is {abs(lower['Revenue change']):,.2f} "
            "source units below the baseline in this simulation; consider a "
            "small controlled test and monitor actual results."
        )
    return suggestions


def run_what_if_simulation(
    filtered_data: pd.DataFrame,
    assumptions: WhatIfAssumptions,
) -> WhatIfSimulationResult:
    """Compare actual filtered revenue with user-assumed price/volume scenarios."""
    assumption_values = _assumption_values(assumptions)
    if filtered_data.empty:
        return _empty_result(
            "empty",
            "No rows match the active filters; there is no sales baseline to simulate.",
            assumption_values,
        )

    required = {"Total", "Unit Price", "Quantity"}
    missing = sorted(required.difference(filtered_data.columns))
    if missing:
        raise ValueError(
            "Cannot simulate price and volume without these fields: "
            + ", ".join(missing)
        )

    sales = filtered_data.copy().reset_index(drop=True)
    numeric = sales[["Total", "Unit Price", "Quantity"]].apply(
        pd.to_numeric, errors="coerce"
    )
    finite_rows = np.isfinite(numeric.to_numpy(dtype=float)).all(axis=1)
    nonnegative_rows = (numeric >= 0).all(axis=1).to_numpy()
    valid_rows = finite_rows & nonnegative_rows
    if not valid_rows.all():
        invalid_count = int((~valid_rows).sum())
        return _empty_result(
            "unavailable",
            f"{invalid_count:,} filtered row(s) have missing or invalid sales, "
            "unit-price, or quantity values. No simulation was produced so the "
            "baseline remains comparable with the dashboard.",
            assumption_values,
        )
    if (numeric["Unit Price"] <= 0).any() or (numeric["Quantity"] <= 0).any():
        return _empty_result(
            "unavailable",
            "Filtered rows must have positive unit prices and quantities. "
            "No simulation was produced.",
            assumption_values,
        )

    sales[["Total", "Unit Price", "Quantity"]] = numeric
    for column in ("Branch", "Product Line"):
        if column not in sales:
            sales[column] = "Unknown"
        sales[column] = (
            sales[column]
            .astype("string")
            .str.strip()
            .replace("", pd.NA)
            .fillna("Unknown")
        )

    selected_rows = (
        pd.Series(True, index=sales.index)
        if assumptions.product_line is None
        else sales["Product Line"] == assumptions.product_line
    )
    if not selected_rows.any():
        return _empty_result(
            "empty",
            "The selected product category has no rows in the currently filtered data.",
            assumption_values,
        )

    price_change = assumption_values["unit_price_change_pct"]
    discount = assumption_values["discount_pct"]
    lower_volume_change = assumption_values["lower_volume_change_pct"]
    higher_volume_change = assumption_values["higher_volume_change_pct"]
    price_factor = (1 + price_change / 100) * (1 - discount / 100)
    actual_revenue = float(sales["Total"].sum())
    lower_revenue = _scenario_revenue(
        sales,
        selected_rows,
        price_factor,
        lower_volume_change,
    )
    higher_revenue = _scenario_revenue(
        sales,
        selected_rows,
        price_factor,
        higher_volume_change,
    )
    lower_total = float(lower_revenue.sum())
    higher_total = float(higher_revenue.sum())

    scenario_rows = [
        {
            "Scenario": "Actual baseline",
            "Volume assumption (%)": 0.0,
            "Actual revenue": actual_revenue,
            "Simulated revenue": actual_revenue,
            "Revenue change": 0.0,
            "Revenue change (%)": 0.0 if actual_revenue > 0 else np.nan,
        }
    ]
    for label, volume_pct, simulated_total in (
        (
            "Lower-volume assumption",
            lower_volume_change,
            lower_total,
        ),
        (
            "Higher-volume assumption",
            higher_volume_change,
            higher_total,
        ),
    ):
        change, change_pct = _revenue_change(actual_revenue, simulated_total)
        scenario_rows.append(
            {
                "Scenario": label,
                "Volume assumption (%)": volume_pct,
                "Actual revenue": actual_revenue,
                "Simulated revenue": simulated_total,
                "Revenue change": change,
                "Revenue change (%)": (
                    change_pct if change_pct is not None else np.nan
                ),
            }
        )
    scenarios = pd.DataFrame(scenario_rows, columns=SCENARIO_COLUMNS)
    branches = _group_comparison(
        sales, "Branch", lower_revenue, higher_revenue
    )
    categories = _group_comparison(
        sales, "Product Line", lower_revenue, higher_revenue
    )
    return WhatIfSimulationResult(
        status="ready",
        message=(
            "Simulated revenue applies the selected unit-price change, discount, "
            "and assumed volume change to filtered Total values for the target "
            "category and assumes the existing tax treatment scales proportionally. "
            "It is an estimate, not a forecast. Costs are unavailable, so profit "
            "is not calculated."
        ),
        assumptions=assumption_values,
        scenarios=scenarios,
        branches=branches,
        categories=categories,
        suggestions=_suggestions(scenarios, assumption_values),
    )


def build_simulation_csv_report(
    result: WhatIfSimulationResult,
) -> pd.DataFrame:
    """Combine simulation assumptions, results, and suggestions for CSV export."""
    assumptions = pd.DataFrame(
        [
            {"Metric": metric, "Value": value}
            for metric, value in result.assumptions.items()
        ]
    ).assign(Section="Assumptions")
    suggestions = pd.DataFrame(
        {"Suggestion": result.suggestions}
    ).assign(Section="Actionable suggestions")
    sections = [
        assumptions,
        result.scenarios.assign(Section="Scenario comparison"),
        result.branches.assign(Section="Branch comparison"),
        result.categories.assign(Section="Category comparison"),
        suggestions,
    ]
    return pd.concat(sections, ignore_index=True, sort=False)


def build_simulation_pdf_report(result: WhatIfSimulationResult) -> bytes:
    """Build an in-memory PDF that distinguishes actuals from estimates."""
    from matplotlib.backends.backend_pdf import PdfPages
    import matplotlib.pyplot as plt

    output = BytesIO()
    navy = "#17233c"
    blue = "#3157a4"
    purple = "#7458d6"
    muted = "#64748b"
    line = "#e4e9f3"

    with PdfPages(output) as pdf:
        if result.status != "ready":
            figure = plt.figure(figsize=(11.7, 8.3), facecolor="white")
            figure.text(
                0.08, 0.88, "WHAT-IF BUSINESS SIMULATOR",
                color=blue, fontsize=11, weight="bold",
            )
            figure.text(
                0.08, 0.78, "No simulation available",
                color=navy, fontsize=22, weight="bold",
            )
            figure.text(
                0.08, 0.68, result.message, color=muted, fontsize=12, wrap=True
            )
            pdf.savefig(figure, bbox_inches="tight")
            plt.close(figure)
            return output.getvalue()

        figure, axes = plt.subplots(
            2, 1, figsize=(11.7, 8.3), facecolor="white",
            gridspec_kw={"height_ratios": [1, 3]},
        )
        figure.suptitle(
            "WHAT-IF BUSINESS SIMULATOR",
            x=0.07, y=0.98, ha="left", color=blue, fontsize=10, weight="bold",
        )
        axes[0].axis("off")
        axes[0].text(
            0, 0.72,
            f"Target: {result.assumptions['product_category']}  |  "
            f"Unit-price change: {result.assumptions['unit_price_change_pct']:+.1f}%  |  "
            f"Discount: {result.assumptions['discount_pct']:.1f}%  |  "
            f"Net unit-price change: "
            f"{result.assumptions['net_unit_price_change_pct']:+.1f}%",
            color=navy, fontsize=10,
        )
        axes[0].text(
            0, 0.3,
            f"Lower-volume assumption: "
            f"{result.assumptions['lower_volume_change_pct']:+.1f}%  |  "
            f"Higher-volume assumption: "
            f"{result.assumptions['higher_volume_change_pct']:+.1f}%",
            color=muted, fontsize=10,
        )

        chart_axis = axes[1]
        colors = [blue, "#4B83D1", purple]
        chart_axis.bar(
            result.scenarios["Scenario"],
            result.scenarios["Simulated revenue"],
            color=colors,
        )
        chart_axis.set_title(
            "Actual baseline vs assumption-based simulated revenue",
            loc="left", color=navy, fontsize=14, weight="bold",
        )
        chart_axis.set_ylabel("Revenue (source units)", color=muted)
        chart_axis.tick_params(axis="x", rotation=10, labelcolor=muted)
        chart_axis.tick_params(axis="y", labelcolor=muted)
        chart_axis.grid(axis="y", color=line, linewidth=0.8)
        chart_axis.set_axisbelow(True)
        chart_axis.spines["top"].set_visible(False)
        chart_axis.spines["right"].set_visible(False)
        chart_axis.spines[["left", "bottom"]].set_color(line)
        for index, row in result.scenarios.iterrows():
            chart_axis.text(
                index,
                row["Simulated revenue"],
                f"{row['Simulated revenue']:,.2f}",
                ha="center",
                va="bottom",
                fontsize=8,
                color=navy,
            )
        figure.text(
            0.07, 0.035,
            "Simulations are assumptions, not forecasts. Profit is not estimated "
            "because cost data is not present in the source CSV.",
            color=muted, fontsize=8,
        )
        figure.tight_layout(rect=(0.04, 0.07, 0.96, 0.93))
        pdf.savefig(figure, bbox_inches="tight")
        plt.close(figure)

        figure, axes = plt.subplots(2, 1, figsize=(11.7, 8.3), facecolor="white")
        figure.suptitle(
            "Branch-wise and category-wise simulation",
            x=0.07, y=0.98, ha="left", color=navy, fontsize=18, weight="bold",
        )
        for axis, table, title in (
            (axes[0], result.branches, "Branch comparison"),
            (axes[1], result.categories, "Product-category comparison"),
        ):
            axis.axis("off")
            axis.set_title(title, loc="left", color=navy, fontsize=12, weight="bold")
            if table.empty:
                axis.text(0, 0.5, "No grouped results are available.", color=muted)
                continue
            display = table.copy()
            for column in display.select_dtypes(include="number").columns:
                display[column] = display[column].map(lambda value: f"{value:,.2f}")
            mpl_table = axis.table(
                cellText=display.values,
                colLabels=display.columns,
                cellLoc="left",
                colLoc="left",
                loc="center",
            )
            mpl_table.auto_set_font_size(False)
            mpl_table.set_fontsize(7)
            mpl_table.scale(1, 1.25)
            for (row_index, _), cell in mpl_table.get_celld().items():
                cell.set_facecolor("#eef2fb" if row_index == 0 else "white")
                cell.set_edgecolor(line)
                if row_index == 0:
                    cell.set_text_props(color=navy, weight="bold")

        y = 0.12
        figure.text(
            0.07, y, "Actionable checks", color=purple, fontsize=10, weight="bold"
        )
        for suggestion in result.suggestions[:3]:
            y -= 0.035
            figure.text(0.08, y, f"- {suggestion}", color=navy, fontsize=8, wrap=True)
        figure.text(
            0.07, 0.035,
            "No profit estimate: the provided sales data contains no reliable unit costs.",
            color=muted, fontsize=8,
        )
        figure.tight_layout(rect=(0.04, 0.18, 0.96, 0.93))
        pdf.savefig(figure, bbox_inches="tight")
        plt.close(figure)

    return output.getvalue()
