import unittest

import pandas as pd

from services.local_csv import LocalCSVError, load_local_csv


def _csv_bytes(rows):
    return pd.DataFrame(rows).to_csv(index=False).encode("utf-8")


class LocalCSVTests(unittest.TestCase):
    def test_valid_uploaded_csv_is_cleaned_in_memory(self):
        content = _csv_bytes(
            [
                {
                    "Invoice ID": "LOCAL-1",
                    "Branch": "A",
                    "City": "City A",
                    "Customer Type": "Member",
                    "Gender": "Female",
                    "Product Line": "Food",
                    "Unit Price": 10,
                    "Quantity": 2,
                    "Tax": 1,
                    "Total": 21,
                    "Date": "2025-01-01",
                    "Time": "12:00",
                    "Payment Method": "Cash",
                    "Rating": 8,
                }
            ]
        )

        result = load_local_csv(content)

        self.assertEqual(len(result), 1)
        self.assertEqual(result.iloc[0]["Invoice ID"], "LOCAL-1")
        self.assertEqual(float(result.iloc[0]["Total"]), 21.0)

    def test_missing_columns_are_reported_without_fallback(self):
        with self.assertRaisesRegex(LocalCSVError, "missing required columns"):
            load_local_csv(b"Invoice ID,Total\nLOCAL-1,10\n")

    def test_empty_or_malformed_upload_is_safe(self):
        with self.assertRaises(LocalCSVError):
            load_local_csv(b"")
        with self.assertRaises(LocalCSVError):
            load_local_csv(b"Invoice ID,Total\n")


if __name__ == "__main__":
    unittest.main()
