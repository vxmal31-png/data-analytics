import unittest

import pandas as pd

from what_if_simulator import (
    WhatIfAssumptions,
    build_simulation_csv_report,
    build_simulation_pdf_report,
    run_what_if_simulation,
)


class WhatIfSimulatorTests(unittest.TestCase):
    def setUp(self):
        self.sales = pd.DataFrame(
            [
                {
                    "Branch": "A",
                    "Product Line": "Electronics",
                    "Unit Price": 100.0,
                    "Quantity": 2,
                    "Total": 210.0,
                },
                {
                    "Branch": "B",
                    "Product Line": "Food",
                    "Unit Price": 80.0,
                    "Quantity": 3,
                    "Total": 252.0,
                },
                {
                    "Branch": "A",
                    "Product Line": "Fashion",
                    "Unit Price": 50.0,
                    "Quantity": 4,
                    "Total": 210.0,
                },
            ]
        )

    def test_category_simulation_scales_only_target_rows(self):
        result = run_what_if_simulation(
            self.sales,
            WhatIfAssumptions(
                unit_price_change_pct=20,
                discount_pct=10,
                downside_volume_change_pct=-50,
                upside_volume_change_pct=50,
                product_line="Electronics",
            ),
        )

        self.assertEqual(result.status, "ready")
        self.assertAlmostEqual(result.scenarios.iloc[0]["Actual revenue"], 672.0)
        self.assertAlmostEqual(
            result.scenarios.iloc[1]["Simulated revenue"], 575.4
        )
        self.assertAlmostEqual(
            result.scenarios.iloc[2]["Simulated revenue"], 802.2
        )
        branch_b = result.branches.set_index("Group").loc["B"]
        self.assertEqual(branch_b["Lower-volume simulated revenue"], 252.0)
        self.assertEqual(branch_b["Higher-volume simulated revenue"], 252.0)
        self.assertAlmostEqual(
            result.categories.set_index("Group").loc["Electronics"][
                "Higher-volume simulated revenue"
            ],
            340.2,
        )
        self.assertIn("not predicted demand", result.suggestions[0])

    def test_empty_and_invalid_sales_are_reported_without_simulating(self):
        empty_result = run_what_if_simulation(
            pd.DataFrame(), WhatIfAssumptions()
        )
        self.assertEqual(empty_result.status, "empty")
        self.assertTrue(empty_result.scenarios.empty)

        invalid_sales = self.sales.copy()
        invalid_sales.loc[0, "Total"] = None
        invalid_result = run_what_if_simulation(
            invalid_sales, WhatIfAssumptions()
        )
        self.assertEqual(invalid_result.status, "unavailable")
        self.assertIn("No simulation was produced", invalid_result.message)

    def test_unknown_category_and_missing_required_fields_are_safe(self):
        result = run_what_if_simulation(
            self.sales,
            WhatIfAssumptions(product_line="Not in filtered data"),
        )
        self.assertEqual(result.status, "empty")
        with self.assertRaisesRegex(ValueError, "Unit Price"):
            run_what_if_simulation(
                self.sales.drop(columns=["Unit Price"]),
                WhatIfAssumptions(),
            )

    def test_assumptions_are_validated(self):
        with self.assertRaisesRegex(ValueError, "greater than -100"):
            run_what_if_simulation(
                self.sales,
                WhatIfAssumptions(unit_price_change_pct=-100),
            )
        with self.assertRaisesRegex(ValueError, "between 0% and 100%"):
            run_what_if_simulation(
                self.sales, WhatIfAssumptions(discount_pct=100)
            )

    def test_csv_and_pdf_reports_disclose_simulation_and_profit_limits(self):
        result = run_what_if_simulation(self.sales, WhatIfAssumptions())
        csv_report = build_simulation_csv_report(result)
        self.assertIn("Assumptions", csv_report["Section"].tolist())
        self.assertIn("Scenario comparison", csv_report["Section"].tolist())
        self.assertTrue(
            csv_report["Value"]
            .dropna()
            .astype(str)
            .str.contains("no cost data")
            .any()
        )

        pdf_report = build_simulation_pdf_report(result)
        self.assertTrue(pdf_report.startswith(b"%PDF-"))


if __name__ == "__main__":
    unittest.main()
