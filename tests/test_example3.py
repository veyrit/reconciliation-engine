import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from reconciliation import reconcile_csv
from tests.test_example1 import read_records, write_reordered


FIXTURES = Path(__file__).parent / "fixtures" / "synthetic"
LEFT = FIXTURES / "example3_left.csv"
RIGHT = FIXTURES / "example3_right.csv"
EQUAL = "Paired, equal amounts"
MISSING_LEFT = "Linked exception, missing left amount"
MISSING_RIGHT = "Linked exception, missing right amount"


class Example3Tests(unittest.TestCase):
    def assert_reconciliation(
        self, left, right, expected_pairs, *, left_totals, right_totals, difference
    ):
        left_records = read_records(left)
        right_records = read_records(right)
        result = reconcile_csv(left, right)
        actual_pairs = []
        for item in result.outcomes:
            self.assertIsNotNone(item.left, item.txn_id)
            self.assertIsNotNone(item.right, item.txn_id)
            actual_pairs.append((
                item.txn_id,
                (item.left.ref, item.left.amount_cents),
                (item.right.ref, item.right.amount_cents),
                item.disposition,
                item.pair_difference_cents,
                item.contribution_cents,
            ))
        self.assertCountEqual(actual_pairs, expected_pairs)

        for prefix, records, rows in (
            ("L", left_records, [item.left for item in result.outcomes]),
            ("R", right_records, [item.right for item in result.outcomes]),
        ):
            expected_rows = [
                (f"{prefix}{i}", fields) for i, fields in enumerate(records, 1)
            ]
            self.assertCountEqual([(row.ref, row.fields) for row in rows], expected_rows)

        self.assertEqual(
            (result.left_known_subtotal_cents, result.left_coverage, result.left_total_cents),
            left_totals,
        )
        self.assertEqual(
            (result.right_known_subtotal_cents, result.right_coverage, result.right_total_cents),
            right_totals,
        )
        self.assertEqual(result.ledger_difference_cents, difference)
        self.assertEqual(result.tolerance_cents, 0)

    def test_contract(self):
        self.assert_reconciliation(
            LEFT, RIGHT, [
                ("TX-301", ("L1", None), ("R1", 0), MISSING_LEFT, None, None),
                ("TX-302", ("L2", 0), ("R2", 0), EQUAL, 0, 0),
                ("TX-303", ("L3", 1250), ("R3", 1250), EQUAL, 0, 0),
            ],
            left_totals=(1250, (2, 3), None),
            right_totals=(1250, (3, 3), 1250),
            difference=None,
        )

    def test_missing_right_amount(self):
        self.assert_reconciliation(
            RIGHT, LEFT, [
                ("TX-301", ("L1", 0), ("R1", None), MISSING_RIGHT, None, None),
                ("TX-302", ("L2", 0), ("R2", 0), EQUAL, 0, 0),
                ("TX-303", ("L3", 1250), ("R3", 1250), EQUAL, 0, 0),
            ],
            left_totals=(1250, (3, 3), 1250),
            right_totals=(1250, (2, 3), None),
            difference=None,
        )

    def test_nonzero_counterpart_on_reordered_ledger(self):
        with TemporaryDirectory() as directory:
            left = Path(directory) / "left.csv"
            right = Path(directory) / "right.csv"
            write_reordered(LEFT, left, ("amount", "txn_id", "currency"), (1, 2, 0))
            right.write_text(
                "currency,memo,txn_id,amount\n"
                "USD,,TX-303,12.51\n"
                'USD,"credit, reviewed",TX-301,-3.75\n'
                "USD,,TX-302,0.00\n",
                encoding="utf-8",
            )
            self.assert_reconciliation(
                left, right, [
                    ("TX-301", ("L3", None), ("R2", -375), MISSING_LEFT, None, None),
                    ("TX-302", ("L1", 0), ("R3", 0), EQUAL, 0, 0),
                    ("TX-303", ("L2", 1250), ("R1", 1251), "Paired, changed amount", -1, -1),
                ],
                left_totals=(1250, (2, 3), None),
                right_totals=(876, (3, 3), 876),
                difference=None,
            )

    def test_replacing_empty_amount_with_zero(self):
        with TemporaryDirectory() as directory:
            left = Path(directory) / "left.csv"
            left.write_bytes(LEFT.read_bytes().replace(b"TX-301,,USD", b"TX-301,0.00,USD", 1))
            self.assert_reconciliation(
                left, RIGHT, [
                    ("TX-301", ("L1", 0), ("R1", 0), EQUAL, 0, 0),
                    ("TX-302", ("L2", 0), ("R2", 0), EQUAL, 0, 0),
                    ("TX-303", ("L3", 1250), ("R3", 1250), EQUAL, 0, 0),
                ],
                left_totals=(1250, (3, 3), 1250),
                right_totals=(1250, (3, 3), 1250),
                difference=0,
            )
