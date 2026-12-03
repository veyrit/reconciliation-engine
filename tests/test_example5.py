import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from reconciliation import reconcile_csv


FIXTURES = Path(__file__).parent / "fixtures" / "synthetic"
LEFT = FIXTURES / "example5_left.csv"
RIGHT_MISSING = FIXTURES / "example5_right_missing_amount.csv"
RIGHT_DUPLICATE = FIXTURES / "example5_right_duplicate_amount.csv"


class Example5Tests(unittest.TestCase):
    def assert_header_error(self, left, right, message):
        with patch("reconciliation.compare_rows") as matcher:
            with self.assertRaises(ValueError) as error:
                reconcile_csv(left, right)
        matcher.assert_not_called()
        self.assertEqual(str(error.exception), message)

    def test_right_missing_amount(self):
        self.assert_header_error(
            LEFT, RIGHT_MISSING, f"right input {RIGHT_MISSING}: missing required header 'amount'"
        )

        control = reconcile_csv(LEFT, LEFT)
        self.assertEqual(
            [(item.txn_id, item.disposition) for item in control.outcomes],
            [("TX-501", "Paired, equal amounts")],
        )
        self.assertEqual(
            (control.left_total_cents, control.right_total_cents, control.ledger_difference_cents),
            (1250, 1250, 0),
        )

    def test_right_duplicate_amount(self):
        self.assert_header_error(
            LEFT, RIGHT_DUPLICATE,
            f"right input {RIGHT_DUPLICATE}: duplicate header 'amount' at columns 2, 3",
        )

    def test_malformed_left(self):
        cases = (
            ("txn_id,amount\nTX-501,12.50\n", "missing required header 'currency'"),
            ("currency,txn_id,amount,currency\nUSD,TX-501,12.50,USD\n",
             "duplicate header 'currency' at columns 1, 4"),
        )
        with TemporaryDirectory() as directory:
            left = Path(directory) / "left.csv"
            for contents, diagnostic in cases:
                with self.subTest(diagnostic=diagnostic):
                    left.write_text(contents, encoding="utf-8")
                    self.assert_header_error(left, LEFT, f"left input {left}: {diagnostic}")

    def test_reordered_nonadjacent_duplicates(self):
        with TemporaryDirectory() as directory:
            right = Path(directory) / "reordered.csv"
            right.write_text(
                '"amount",txn_id,"source,note",amount,currency,amount\n'
                "12.50,TX-501,amount,21.50,USD,7.50\n",
                encoding="utf-8",
            )
            self.assert_header_error(
                LEFT, right, f"right input {right}: duplicate header 'amount' at columns 1, 4, 6"
            )
