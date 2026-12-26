import json
import os
import unittest
from unittest.mock import MagicMock, patch

import pandas as pd

from analysis import filter_sales_data
from data_cleaning import clean_dataframe
from sales_chatbot import (
    LocalLLMConfig,
    LocalLLMConfigurationError,
    answer_sales_question,
    get_local_llm_config,
)


def build_sales_data():
    rows = [
        ("INV-1", "A", "Food", "Cash", "2025-01-10", 100, 1),
        ("INV-2", "A", "Food", "Cash", "2025-02-10", 200, 2),
        ("INV-3", "A", "Health", "Cash", "2025-03-10", 50, 1),
        ("INV-4", "B", "Health", "Card", "2025-03-11", 150, 3),
    ]
    data = pd.DataFrame(
        [
            {
                "Invoice ID": invoice,
                "Branch": branch,
                "City": "Test City",
                "Customer Type": "Member",
                "Gender": "Female",
                "Product Line": category,
                "Unit Price": total / quantity,
                "Quantity": quantity,
                "Tax": 0,
                "Total": total,
                "Date": date,
                "Time": "12:00",
                "Payment Method": payment,
                "Rating": 8,
            }
            for invoice, branch, category, payment, date, total, quantity in rows
        ]
    )
    return clean_dataframe(data)


class SalesChatbotTests(unittest.TestCase):
    def setUp(self):
        self.data = build_sales_data()

    def test_answers_common_questions_from_filtered_data(self):
        expected = {
            "Which branch has the highest revenue?": ("Branch A", "350.00"),
            "Which category performs best?": ("Food", "300.00"),
            "What is the total revenue?": ("500.00", "4 distinct transactions"),
            "Which payment method is most popular?": ("Cash", "3 distinct transactions"),
            "Which category needs improvement?": ("Health", "lowest category revenue"),
        }
        for question, snippets in expected.items():
            with self.subTest(question=question):
                answer = answer_sales_question(question, self.data)
                for snippet in snippets:
                    self.assertIn(snippet, answer.message)

    def test_chatbot_calculates_only_from_active_filters(self):
        filtered = filter_sales_data(self.data, branches=["B"])
        revenue = answer_sales_question("What is the total revenue?", filtered)
        branch = answer_sales_question(
            "Which branch has the highest revenue?", filtered
        )

        self.assertIn("150.00 source units", revenue.message)
        self.assertIn("Branch B", branch.message)
        self.assertIn("branch: B", revenue.message)

    def test_branch_comparison_and_monthly_trend_include_data(self):
        comparison = answer_sales_question(
            "Compare Branch A and Branch B.", self.data
        )
        monthly = answer_sales_question(
            "What are the monthly sales trends?", self.data
        )

        self.assertIn("leads by 200.00", comparison.message)
        self.assertEqual(comparison.table["Branch"].tolist(), ["A", "B"])
        self.assertEqual(comparison.chart_type, "bar")
        self.assertEqual(len(monthly.table), 3)
        self.assertEqual(monthly.chart_type, "line")
        self.assertIn("not a forecast", monthly.message)

    def test_business_actions_use_evidence_based_recommendations(self):
        answer = answer_sales_question(
            "What business actions do you recommend?", self.data
        )

        self.assertIsNotNone(answer.table)
        self.assertIn("evidence-based", answer.message)
        self.assertIn("Recommendation", answer.table.columns)
        self.assertIn("Evidence", answer.table.columns)

    def test_unknown_missing_branch_and_empty_data_are_safe(self):
        unknown = answer_sales_question("Who won the lottery?", self.data)
        missing_branch = answer_sales_question(
            "Compare Branch A and Branch C.", self.data
        )
        empty = answer_sales_question(
            "What is the total revenue?", pd.DataFrame()
        )

        self.assertIn("No figures were inferred", unknown.message)
        self.assertIn("No filtered data was found for branch C", missing_branch.message)
        self.assertIn("No sales rows match", empty.message)

    def test_optional_local_model_configuration_is_opt_in_and_loopback_only(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(get_local_llm_config())

        with patch.dict(
            os.environ,
            {
                "SUPERMARKET_CHAT_LLM_URL": "http://127.0.0.1:11434/api/generate",
                "SUPERMARKET_CHAT_LLM_MODEL": "llama3.2",
            },
            clear=True,
        ):
            config = get_local_llm_config()
            self.assertEqual(config.model, "llama3.2")

        with patch.dict(
            os.environ,
            {
                "SUPERMARKET_CHAT_LLM_URL": "https://example.com/api/generate",
                "SUPERMARKET_CHAT_LLM_MODEL": "model",
            },
            clear=True,
        ):
            with self.assertRaises(LocalLLMConfigurationError):
                get_local_llm_config()

    def test_optional_local_model_only_classifies_and_never_receives_sales_rows(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(
            {
                "response": json.dumps(
                    {"intent": "branch_compare", "branches": ["A", "B"]}
                )
            }
        ).encode("utf-8")
        config = LocalLLMConfig(
            url="http://127.0.0.1:11434/api/generate",
            model="test-model",
        )

        with patch("sales_chatbot.urlopen", return_value=response) as open_url:
            answer = answer_sales_question(
                "Can you contrast those two stores?",
                self.data,
                local_llm_config=config,
            )

        self.assertIn("figures below were calculated", answer.message)
        self.assertIn("leads by 200.00", answer.message)
        request_body = json.loads(open_url.call_args.args[0].data.decode("utf-8"))
        self.assertIn("Can you contrast those two stores?", request_body["prompt"])
        self.assertNotIn("500", request_body["prompt"])


if __name__ == "__main__":
    unittest.main()
