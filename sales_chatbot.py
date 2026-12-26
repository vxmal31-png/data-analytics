"""Dataset-grounded question handling for the supermarket sales assistant."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
import re
from typing import Any, Literal
from urllib.error import URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

import pandas as pd

from analysis import build_analysis
from business_recommendations import analyze_business_recommendations

ChartType = Literal["bar", "line"]
SUPPORTED_INTENTS = {
    "branch_compare",
    "branch_highest",
    "category_best",
    "category_improvement",
    "total_revenue",
    "payment_popular",
    "monthly_trends",
    "recommendations",
    "unknown",
}


@dataclass(frozen=True)
class ChatbotAnswer:
    """A verified text answer and optional table/chart for the UI."""

    message: str
    table: pd.DataFrame | None = None
    chart_data: pd.DataFrame | None = None
    chart_type: ChartType | None = None
    chart_x: str | None = None
    chart_y: str | None = None
    chart_title: str | None = None


@dataclass(frozen=True)
class LocalLLMConfig:
    """Opt-in Ollama-compatible local endpoint settings."""

    url: str
    model: str


class LocalLLMConfigurationError(ValueError):
    """Raised when optional local-model settings are incomplete or unsafe."""


class LocalLLMError(RuntimeError):
    """Raised when a configured local model cannot classify a question."""


def _is_valid_local_llm_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    return (
        parsed.scheme in {"http", "https"}
        and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        and parsed.path.rstrip("/").endswith("/api/generate")
        and parsed.username is None
        and parsed.password is None
        and not parsed.query
        and not parsed.fragment
    )


def get_local_llm_config() -> LocalLLMConfig | None:
    """Read optional local-model settings; remote hosts are deliberately rejected."""
    url = os.getenv("SUPERMARKET_CHAT_LLM_URL", "").strip()
    model = os.getenv("SUPERMARKET_CHAT_LLM_MODEL", "").strip()
    if not url and not model:
        return None
    if not url or not model:
        raise LocalLLMConfigurationError(
            "Set both SUPERMARKET_CHAT_LLM_URL and SUPERMARKET_CHAT_LLM_MODEL."
        )

    if not _is_valid_local_llm_url(url):
        raise LocalLLMConfigurationError(
            "The optional sales chatbot model must use an Ollama-compatible "
            "/api/generate endpoint on localhost, 127.0.0.1, or ::1."
        )
    return LocalLLMConfig(url=url, model=model)


def _branch_names(question: str) -> list[str]:
    return re.findall(
        r"\bbranch\s+([a-z0-9][a-z0-9_-]*)",
        question,
        flags=re.IGNORECASE,
    )


def _rule_based_intent(question: str) -> tuple[str, list[str]]:
    text = re.sub(r"\s+", " ", question.casefold()).strip()
    branches = _branch_names(question)
    compare_words = ("compare", "versus", " vs ", "difference between")
    if len(branches) >= 2 and any(term in f" {text} " for term in compare_words):
        return "branch_compare", branches[:2]

    if any(term in text for term in ("monthly", "month-by-month", "by month", "monthly trend")):
        return "monthly_trends", []
    if any(term in text for term in ("recommend", "business action", "what should we do")):
        return "recommendations", []
    if any(term in text for term in ("improve", "improvement", "lowest", "underperform", "weakest")) and any(
        term in text for term in ("category", "categories", "product line")
    ):
        return "category_improvement", []
    if "payment" in text and any(
        term in text for term in ("popular", "common", "most used", "top")
    ):
        return "payment_popular", []
    if "branch" in text and any(
        term in text for term in ("highest", "best", "top", "most revenue")
    ):
        return "branch_highest", []
    if any(term in text for term in ("category", "categories", "product line")) and any(
        term in text for term in ("best", "highest", "top", "perform")
    ):
        return "category_best", []
    if ("total" in text or "overall" in text) and any(
        term in text for term in ("revenue", "sales")
    ):
        return "total_revenue", []
    return "unknown", []


def _classify_with_local_llm(
    question: str, config: LocalLLMConfig
) -> tuple[str, list[str]]:
    if not _is_valid_local_llm_url(config.url):
        raise LocalLLMError(
            "Only a loopback Ollama-compatible /api/generate endpoint is allowed."
        )
    prompt = (
        "Classify the user's supermarket-sales question. Return JSON only with "
        'keys "intent" and "branches". intent must be one of: '
        + ", ".join(sorted(SUPPORTED_INTENTS))
        + '. branches must be an array of branch labels, usually empty. '
        "Do not answer the question or create sales facts. "
        f"Question: {question}"
    )
    request_body = json.dumps(
        {"model": config.model, "prompt": prompt, "stream": False, "format": "json"}
    ).encode("utf-8")
    request = Request(
        config.url,
        data=request_body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=8) as response:
            payload = json.loads(response.read().decode("utf-8"))
        parsed = json.loads(payload["response"])
    except (URLError, TimeoutError, json.JSONDecodeError, KeyError, TypeError) as error:
        raise LocalLLMError(
            "The configured local model could not classify this question."
        ) from error

    if not isinstance(parsed, dict):
        raise LocalLLMError(
            "The configured local model returned an invalid response."
        )
    intent = parsed.get("intent")
    branches = parsed.get("branches", [])
    if (
        not isinstance(intent, str)
        or intent not in SUPPORTED_INTENTS
        or not isinstance(branches, list)
    ):
        raise LocalLLMError(
            "The configured local model returned an unsupported classification."
        )
    normalized_branches = [str(branch).strip() for branch in branches if str(branch).strip()]
    if intent == "branch_compare" and len(normalized_branches) < 2:
        raise LocalLLMError(
            "The configured local model did not identify two branches to compare."
        )
    return intent, normalized_branches[:2]


def _scope_description(data: pd.DataFrame) -> str:
    if "Date" not in data:
        return f"Based on {len(data):,} currently filtered rows."
    dates = pd.to_datetime(data["Date"], errors="coerce").dropna()
    if dates.empty:
        return f"Based on {len(data):,} currently filtered rows."
    scope = (
        f"Based on {len(data):,} currently filtered rows from "
        f"{dates.min():%Y-%m-%d} through {dates.max():%Y-%m-%d}"
    )
    observed_groups = []
    for column, label in (
        ("Branch", "branch"),
        ("City", "city"),
        ("Product Line", "product category"),
        ("Customer Type", "customer type"),
    ):
        if column not in data:
            continue
        values = sorted(data[column].dropna().astype(str).unique().tolist())
        if not values:
            continue
        if len(values) <= 3:
            observed_groups.append(f"{label}: {', '.join(values)}")
        else:
            observed_groups.append(f"{label}: {len(values)} values")
    if observed_groups:
        scope += f" Visible groups: {'; '.join(observed_groups)}."
    else:
        scope += "."
    return scope


def _answer(
    intent: str,
    branches: list[str],
    data: pd.DataFrame,
    analysis: dict[str, Any],
    local_llm_used: bool,
) -> ChatbotAnswer:
    scope = _scope_description(data)
    local_note = (
        " A configured local model interpreted the wording; all figures below "
        "were calculated from the filtered dataset."
        if local_llm_used
        else ""
    )

    if intent == "total_revenue":
        total = analysis["kpis"]["total_revenue"]
        transactions = analysis["kpis"]["total_sales"]
        return ChatbotAnswer(
            f"Total revenue is {total:,.2f} source units across "
            f"{transactions:,} distinct transactions. This sums the dashboard's "
            f"cleaned Total values; the source does not specify a currency. "
            f"{scope}{local_note}"
        )

    if intent == "branch_highest":
        table = analysis["branch"]
        if table.empty:
            return ChatbotAnswer(f"No branch data is available. {scope}")
        leader = table.iloc[0]
        return ChatbotAnswer(
            f"Branch {leader['Branch']} has the highest filtered revenue at "
            f"{leader['Revenue']:,.2f} source units across "
            f"{int(leader['Transactions']):,} transactions. This ranks sales, "
            f"not profit. {scope}{local_note}",
            table=table,
            chart_data=table,
            chart_type="bar",
            chart_x="Branch",
            chart_y="Revenue",
            chart_title="Filtered revenue by branch",
        )

    if intent == "category_best":
        table = analysis["category"]
        if table.empty:
            return ChatbotAnswer(f"No product-category data is available. {scope}")
        leader = table.iloc[0]
        return ChatbotAnswer(
            f"{leader['Product Line']} is the best-performing available category "
            f"by revenue: {leader['Revenue']:,.2f} source units. The dataset has "
            f"category names, not individual product names or SKUs. {scope}{local_note}",
            table=table,
            chart_data=table,
            chart_type="bar",
            chart_x="Product Line",
            chart_y="Revenue",
            chart_title="Revenue by product category",
        )

    if intent == "category_improvement":
        table = analysis["category"].sort_values(
            ["Revenue", "Product Line"], ascending=[True, True], kind="stable"
        ).reset_index(drop=True)
        if table.empty:
            return ChatbotAnswer(f"No product-category data is available. {scope}")
        lowest = table.iloc[0]
        if len(table) == 1:
            explanation = (
                f"Only one category, {lowest['Product Line']}, appears in the "
                f"filtered data, so a relative comparison is not possible. Its "
                f"revenue is {lowest['Revenue']:,.2f} source units."
            )
        else:
            explanation = (
                f"{lowest['Product Line']} has the lowest category revenue in "
                f"the filtered data: {lowest['Revenue']:,.2f} source units. "
                "This is a relative ranking, not evidence of a loss or its cause."
            )
        return ChatbotAnswer(
            f"{explanation} Review its sales mix, availability, and local context "
            f"before changing promotions or assortment. {scope}{local_note}",
            table=table,
            chart_data=table,
            chart_type="bar",
            chart_x="Product Line",
            chart_y="Revenue",
            chart_title="Categories ranked by revenue",
        )

    if intent == "payment_popular":
        table = analysis["payment_method"].sort_values(
            ["Transactions", "Payment Method"],
            ascending=[False, True],
            kind="stable",
        ).reset_index(drop=True)
        if table.empty:
            return ChatbotAnswer(f"No payment-method data is available. {scope}")
        leader = table.iloc[0]
        return ChatbotAnswer(
            f"{leader['Payment Method']} is the most-used payment method with "
            f"{int(leader['Transactions']):,} distinct transactions. Popularity "
            f"is measured by transaction count, not revenue. {scope}{local_note}",
            table=table,
            chart_data=table,
            chart_type="bar",
            chart_x="Payment Method",
            chart_y="Transactions",
            chart_title="Transactions by payment method",
        )

    if intent == "branch_compare":
        table = analysis["branch"]
        available = {
            str(value).casefold(): str(value) for value in table["Branch"].tolist()
        }
        missing = [name for name in branches if name.casefold() not in available]
        if missing:
            labels = ", ".join(str(value) for value in table["Branch"].tolist())
            unavailable = ", ".join(missing)
            return ChatbotAnswer(
                f"No filtered data was found for branch {unavailable}. "
                f"Available branches: {labels or 'none'}. {scope}"
            )
        selected_rows = []
        for requested in branches:
            label = available[requested.casefold()]
            selected_rows.append(table[table["Branch"].astype(str) == label].iloc[0])
        comparison = pd.DataFrame(selected_rows).reset_index(drop=True)
        left, right = comparison.iloc[0], comparison.iloc[1]
        difference = float(left["Revenue"] - right["Revenue"])
        if difference > 0:
            comparison_text = (
                f"Branch {left['Branch']} leads by {difference:,.2f} source units."
            )
        elif difference < 0:
            comparison_text = (
                f"Branch {right['Branch']} leads by {abs(difference):,.2f} source units."
            )
        else:
            comparison_text = "Both branches have the same filtered revenue."
        comparison["Revenue difference vs first branch"] = [
            0.0,
            -difference,
        ]
        return ChatbotAnswer(
            f"Branch {left['Branch']} revenue is {left['Revenue']:,.2f} and "
            f"Branch {right['Branch']} revenue is {right['Revenue']:,.2f} source "
            f"units. {comparison_text} {scope}{local_note}",
            table=comparison,
            chart_data=comparison,
            chart_type="bar",
            chart_x="Branch",
            chart_y="Revenue",
            chart_title="Filtered branch comparison",
        )

    if intent == "monthly_trends":
        table = analysis["monthly"]
        if table.empty:
            return ChatbotAnswer(f"No monthly sales data is available. {scope}")
        return ChatbotAnswer(
            "Here are monthly revenue totals for the active filters. The chart "
            "shows historical sales and is not a forecast. "
            f"{scope}{local_note}",
            table=table,
            chart_data=table,
            chart_type="line",
            chart_x="Month",
            chart_y="Revenue",
            chart_title="Monthly filtered revenue",
        )

    if intent == "recommendations":
        result = analyze_business_recommendations(data)
        table = result.recommendations.head(5).copy()
        if table.empty:
            return ChatbotAnswer(
                "No recommendation rules were triggered by the current filtered "
                "data. This does not mean every business area is optimal. "
                f"{scope}{local_note}"
            )
        return ChatbotAnswer(
            f"I found {len(result.recommendations):,} evidence-based "
            f"recommendation(s); showing up to five below. Each action includes "
            f"its measured evidence, and revenue is not profit. {scope}{local_note}",
            table=table,
        )

    return ChatbotAnswer(
        "I can answer questions about total revenue, top or low-performing "
        "branches/categories, payment popularity, branch comparisons, monthly "
        "sales, and data-backed business actions. Try one of the suggested "
        "questions below. No figures were inferred."
    )


def answer_sales_question(
    question: str,
    filtered_data: pd.DataFrame,
    local_llm_config: LocalLLMConfig | None = None,
) -> ChatbotAnswer:
    """Answer supported questions from the filtered sales and shared analytics."""
    if not isinstance(question, str) or not question.strip():
        return ChatbotAnswer("Please enter a sales question.")
    if filtered_data.empty:
        return ChatbotAnswer(
            "No sales rows match the active filters, so I cannot calculate an "
            "answer. Adjust the sidebar filters and ask again."
        )

    intent, branches = _rule_based_intent(question)
    local_llm_used = False
    if intent == "unknown" and local_llm_config is not None:
        try:
            intent, branches = _classify_with_local_llm(
                question.strip(), local_llm_config
            )
            local_llm_used = intent != "unknown"
        except LocalLLMError as error:
            return ChatbotAnswer(
                f"{error} The local rule-based assistant remains available. "
                "Try a suggested question; no figures were generated."
            )

    if intent == "unknown":
        return _answer(intent, branches, filtered_data, {}, local_llm_used)
    analysis = build_analysis(filtered_data)
    return _answer(intent, branches, filtered_data, analysis, local_llm_used)
