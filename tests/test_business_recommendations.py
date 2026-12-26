import unittest

import pandas as pd

from analysis import filter_sales_data
from business_recommendations import (
    analyze_business_recommendations,
    build_business_csv_report,
    build_business_pdf_report,
)


class BusinessRecommendationTests(unittest.TestCase):
    def setUp(self):
        self.data = pd.DataFrame(
            [
                ("A", "Food", "Cash", "2025-01-10", 100, 10, "A-1"),
                ("B", "Beauty", "Card", "2025-01-11", 50, 5, "B-1"),
                ("A", "Food", "Cash", "2025-02-10", 200, 20, "A-2"),
                ("B", "Beauty", "Card", "2025-02-11", 100, 10, "B-2"),
                ("A", "Food", "Cash", "2025-03-10", 300, 30, "A-3"),
                ("B", "Beauty", "Card", "2025-03-11", 75, 7, "B-3"),
                ("A", "Food", "Cash", "2025-04-10", 150, 15, "A-4"),
                ("B", "Beauty", "Card", "2025-04-11", 150, 15, "B-4"),
            ],
            columns=[
                "Branch",
                "Product Line",
                "Payment Method",
                "Date",
                "Total",
                "Quantity",
                "Invoice ID",
            ],
        )
        self.data["Date"] = pd.to_datetime(self.data["Date"])

    def test_analysis_uses_filtered_records_and_calculates_monthly_growth(self):
        filtered = filter_sales_data(self.data, branches=["B"])
        result = analyze_business_recommendations(filtered)

        self.assertEqual(result.summary["total_revenue"], 375.0)
        self.assertEqual(result.summary["highest_revenue_branch"]["label"], "B")
        self.assertAlmostEqual(result.summary["latest_month_growth_pct"], 100.0)
        self.assertEqual(result.top_categories["Product Line"].tolist(), ["Beauty"])
        self.assertTrue(result.low_revenue_categories.empty)

    def test_yearly_totals_include_only_rows_remaining_after_filtering(self):
        extra_year = self.data.iloc[[0]].copy()
        extra_year["Date"] = pd.Timestamp("2026-01-05")
        extra_year["Total"] = 75
        extra_year["Invoice ID"] = "A-2026"
        sales = pd.concat([self.data, extra_year], ignore_index=True)
        filtered = filter_sales_data(sales, branches=["A"])

        result = analyze_business_recommendations(filtered)

        self.assertEqual(result.yearly_sales["Year"].tolist(), [2025, 2026])
        self.assertEqual(result.yearly_sales["Revenue"].tolist(), [750, 75])
        self.assertEqual(result.yearly_sales["Transactions"].tolist(), [4, 1])

    def test_rankings_and_relative_low_sales_alerts_are_data_based(self):
        result = analyze_business_recommendations(self.data)

        self.assertEqual(result.summary["lowest_revenue_branch"]["label"], "B")
        self.assertEqual(result.summary["lowest_performing_category"]["label"], "Beauty")
        self.assertEqual(result.top_categories["Product Line"].tolist(), ["Food", "Beauty"])
        self.assertEqual(
            result.top_categories["Quantity Sold"].tolist(),
            [75, 37],
        )
        self.assertEqual(
            result.low_revenue_categories["Product Line"].tolist(),
            ["Beauty", "Food"],
        )
        low_sales = result.trend_alerts[
            result.trend_alerts["Type"] == "Low relative sales"
        ]
        self.assertEqual(len(low_sales), 2)
        self.assertTrue(
            low_sales["Evidence"].str.contains("not an absolute sales threshold").all()
        )

    def test_empty_and_invalid_sales_are_safe(self):
        empty_result = analyze_business_recommendations(
            pd.DataFrame(columns=["Date", "Total"])
        )
        invalid_result = analyze_business_recommendations(
            pd.DataFrame({"Date": ["not a date"], "Total": ["not revenue"]})
        )

        self.assertEqual(empty_result.status, "empty")
        self.assertEqual(invalid_result.status, "empty")
        self.assertIsNone(empty_result.summary["latest_month_growth_pct"])
        self.assertTrue(empty_result.top_categories.empty)
        self.assertGreater(len(build_business_csv_report(empty_result)), 0)

    def test_csv_and_pdf_exports_contain_report_sections(self):
        result = analyze_business_recommendations(self.data)
        report_csv = build_business_csv_report(result)
        report_pdf = build_business_pdf_report(result)

        self.assertIn("Best-selling categories", report_csv["Section"].tolist())
        self.assertIn("Yearly sales", report_csv["Section"].tolist())
        self.assertIn("Recommendations", report_csv["Section"].tolist())
        self.assertTrue(report_pdf.startswith(b"%PDF-"))
        self.assertGreater(len(report_pdf), 1_000)

    def test_top_category_ranking_is_capped_at_ten(self):
        data = pd.DataFrame(
            {
                "Date": ["2025-01-01"] * 12,
                "Total": list(range(1, 13)),
                "Quantity": list(range(1, 13)),
                "Product Line": [f"Category {number:02d}" for number in range(12)],
            }
        )
        result = analyze_business_recommendations(data)

        self.assertEqual(len(result.top_categories), 10)
        self.assertEqual(result.top_categories["Rank"].tolist(), list(range(1, 11)))
        self.assertEqual(result.top_categories.iloc[0]["Product Line"], "Category 11")

    def test_recommendations_assign_high_medium_and_low_priorities(self):
        rows = []
        monthly_branch_sales = (
            ("2025-01", 80, 20),
            ("2025-02", 80, 20),
            ("2025-03", 80, 20),
            ("2025-04", 40, 10),
            ("2025-05", 40, 10),
            ("2025-06", 40, 10),
        )
        for month, food_revenue, beauty_revenue in monthly_branch_sales:
            rows.extend(
                [
                    {
                        "Date": f"{month}-10",
                        "Total": food_revenue,
                        "Quantity": 4,
                        "Invoice ID": f"{month}-A",
                        "Branch": "A",
                        "Product Line": "Food",
                        "Rating": 4,
                    },
                    {
                        "Date": f"{month}-11",
                        "Total": beauty_revenue,
                        "Quantity": 1,
                        "Invoice ID": f"{month}-B",
                        "Branch": "B",
                        "Product Line": "Beauty",
                        "Rating": 4,
                    },
                ]
            )

        result = analyze_business_recommendations(pd.DataFrame(rows))

        self.assertTrue({"High", "Medium", "Low"}.issubset(
            set(result.recommendations["Priority"])
        ))
        self.assertIn(
            "Unusual monthly change",
            result.trend_alerts["Type"].tolist(),
        )


if __name__ == "__main__":
    unittest.main()
