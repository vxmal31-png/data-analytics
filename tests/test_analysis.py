import unittest

import pandas as pd

from analysis import build_analysis, filter_sales_data


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        self.data = pd.DataFrame(
            [
                {
                    "Invoice ID": "INV-1",
                    "Branch": "A",
                    "City": "City A",
                    "Customer Type": "Member",
                    "Gender": "Female",
                    "Product Line": "Food",
                    "Unit Price": 10,
                    "Quantity": 2,
                    "Tax": 1,
                    "Total": 21,
                    "Date": pd.Timestamp("2025-01-01"),
                    "Time": "12:00",
                    "Payment Method": "Cash",
                    "Rating": 8,
                },
                {
                    "Invoice ID": "INV-1",
                    "Branch": "A",
                    "City": "City A",
                    "Customer Type": "Member",
                    "Gender": "Female",
                    "Product Line": "Food",
                    "Unit Price": 10,
                    "Quantity": 1,
                    "Tax": 0.5,
                    "Total": 10.5,
                    "Date": pd.Timestamp("2025-01-01"),
                    "Time": "12:00",
                    "Payment Method": "Cash",
                    "Rating": 8,
                },
                {
                    "Invoice ID": "INV-2",
                    "Branch": "B",
                    "City": "City B",
                    "Customer Type": "Normal",
                    "Gender": "Male",
                    "Product Line": "Beauty",
                    "Unit Price": 20,
                    "Quantity": 1,
                    "Tax": 1,
                    "Total": 21,
                    "Date": pd.Timestamp("2026-01-01"),
                    "Time": "13:00",
                    "Payment Method": "Card",
                    "Rating": 6,
                },
            ]
        )

    def test_kpis_and_sales_comparison_use_actual_filtered_rows(self):
        filtered = filter_sales_data(self.data, branches=["A"])
        result = build_analysis(filtered)

        self.assertEqual(result["kpis"]["total_transactions"], 1)
        self.assertEqual(result["kpis"]["total_revenue"], 31.5)
        self.assertEqual(result["kpis"]["average_sale"], 31.5)
        self.assertEqual(result["kpis"]["total_quantity"], 3)
        self.assertEqual(result["kpis"]["annual_sales"], 31.5)
        self.assertEqual(result["kpis"]["annual_sales_year"], 2025)
        self.assertEqual(result["yearly"]["Revenue"].tolist(), [31.5])
        self.assertEqual(
            result["sales_comparison"]["Scope"].tolist(),
            ["Branch", "Product category"],
        )
        self.assertEqual(
            result["sales_comparison"]["Revenue"].tolist(),
            [31.5, 31.5],
        )

    def test_empty_data_returns_zero_kpis_and_empty_comparison(self):
        result = build_analysis(self.data.iloc[0:0])

        self.assertEqual(result["kpis"]["total_transactions"], 0)
        self.assertEqual(result["kpis"]["average_sale"], 0.0)
        self.assertTrue(result["sales_comparison"].empty)


if __name__ == "__main__":
    unittest.main()
