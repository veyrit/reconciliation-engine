import unittest

from reconciliation import reconcile_csv
from reconciliation.export import write_export
from tests import test_export as v1
from tests.test_example5 import LEFT, RIGHT_DUPLICATE, RIGHT_MISSING


class Example5ExportTests(unittest.TestCase):
    assert_sheet = v1.ExportTests.assert_sheet
    assert_export = v1.ExportTests.assert_export

    def setUp(self):
        v1.ExportTests.setUp(self)
        self.left_bytes = LEFT.read_bytes()
        self.left.write_bytes(self.left_bytes)

    def assert_right_header_failure(self, right_fixture, diagnostic):
        right_bytes = right_fixture.read_bytes()
        self.right.write_bytes(right_bytes)

        result = None
        with self.assertRaises(ValueError) as error:
            result = reconcile_csv(self.left, self.right)
            write_export(result, self.destination)

        self.assertEqual(str(error.exception), f"right input {self.right}: {diagnostic}")
        self.assertIsNone(result)
        self.assertFalse(self.destination.exists())
        self.assertEqual(set(self.parent.iterdir()), {self.left, self.right})
        self.assertEqual(self.left.read_bytes(), self.left_bytes)
        self.assertEqual(self.right.read_bytes(), right_bytes)

    def test_right_missing_amount_header(self):
        self.assert_right_header_failure(RIGHT_MISSING, "missing required header 'amount'")

    def test_right_duplicate_amount_header(self):
        self.assert_right_header_failure(RIGHT_DUPLICATE, "duplicate header 'amount' at columns 2, 3")

    def test_valid_control_publishes_v1(self):
        self.right.write_bytes(self.left_bytes)
        result = reconcile_csv(self.left, self.right)
        write_export(result, self.destination)

        self.assert_export(
            self.left_bytes, self.left_bytes,
            {
                "currency": "USD", "tolerance_cents": 0,
                "left_total_cents": 1250, "right_total_cents": 1250, "ledger_difference_cents": 0,
                "left_row_count": 1, "right_row_count": 1, "outcome_count": 1,
            },
            [("TX-501", "Paired, equal amounts", "L1", "R1", 0, 0)],
            [
                ("left", "L1", "TX-501", "12.50", "USD"),
                ("right", "R1", "TX-501", "12.50", "USD"),
            ],
        )
        self.assertEqual(self.left.read_bytes(), self.left_bytes)
        self.assertEqual(self.right.read_bytes(), self.left_bytes)
