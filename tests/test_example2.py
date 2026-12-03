import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from reconciliation import reconcile_csv
from tests.test_example1 import read_records, write_reordered


FIXTURES = Path(__file__).parent / "fixtures" / "synthetic"
LEFT = FIXTURES / "example2_left.csv"
RIGHT = FIXTURES / "example2_right.csv"
REPEATED_KEY = ("A|B", "C")
UNIQUE_KEY = ("A", "B|C")


class Example2Tests(unittest.TestCase):
    def assert_reconciliation(self, left, right, expected_outcomes, expected_totals):
        left_records = read_records(left)
        right_records = read_records(right)
        result = reconcile_csv(left, right, key_fields=("account", "ref"))
        actual_outcomes = [
            (
                item.txn_id,
                item.left.ref if item.left else None,
                item.right.ref if item.right else None,
                item.disposition,
                item.pair_difference_cents,
                item.contribution_cents,
            )
            for item in result.outcomes
        ]
        self.assertCountEqual(actual_outcomes, expected_outcomes)

        for prefix, records, rows in (
            ("L", left_records, [item.left for item in result.outcomes]),
            ("R", right_records, [item.right for item in result.outcomes]),
        ):
            expected_rows = [(f"{prefix}{i}", fields) for i, fields in enumerate(records, 1)]
            self.assertCountEqual(
                [(row.ref, row.fields) for row in rows if row is not None], expected_rows
            )
        self.assertEqual(
            (result.left_total_cents, result.right_total_cents, result.ledger_difference_cents),
            expected_totals,
        )
        self.assertEqual(
            sum(item.contribution_cents for item in result.outcomes), result.ledger_difference_cents
        )
        self.assertEqual(result.tolerance_cents, 0)

    def assert_contract(self, left, right, left_refs, right_refs):
        first_duplicate, unique_left, last_duplicate = left_refs
        unique_right, right_duplicate = right_refs
        reason = "Quarantine, duplicate key on left (2 left, 1 right)"
        self.assert_reconciliation(left, right, [
            (REPEATED_KEY, first_duplicate, None, reason, None, 1200),
            (UNIQUE_KEY, unique_left, unique_right, "Paired, equal amounts", 0, 0),
            (REPEATED_KEY, last_duplicate, None, reason, None, 500),
            (REPEATED_KEY, None, right_duplicate, reason, None, -1200),
        ], (2425, 1925, 500))

    def test_contract(self):
        self.assert_contract(LEFT, RIGHT, ("L1", "L2", "L3"), ("R1", "R2"))

    def test_independent_permutations(self):
        with TemporaryDirectory() as directory:
            left = Path(directory) / "left.csv"
            right = Path(directory) / "right.csv"
            left_headers = ("ref", "currency", "amount", "account")
            right_headers = ("amount", "account", "currency", "ref")
            write_reordered(LEFT, left, left_headers, (0, 1, 2))
            write_reordered(RIGHT, right, right_headers, (0, 1))
            self.assert_contract(left, right, ("L1", "L2", "L3"), ("R1", "R2"))

            write_reordered(LEFT, left, left_headers, (2, 0, 1))
            self.assert_contract(left, right, ("L2", "L3", "L1"), ("R1", "R2"))
            write_reordered(RIGHT, right, right_headers, (1, 0))
            self.assert_contract(left, right, ("L2", "L3", "L1"), ("R2", "R1"))

    def test_right_only_duplicate(self):
        reason = "Quarantine, duplicate key on right (1 left, 2 right)"
        self.assert_reconciliation(RIGHT, LEFT, [
            (UNIQUE_KEY, "L1", "R2", "Paired, equal amounts", 0, 0),
            (REPEATED_KEY, "L2", None, reason, None, 1200),
            (REPEATED_KEY, None, "R1", reason, None, -1200),
            (REPEATED_KEY, None, "R3", reason, None, -500),
        ], (1925, 2425, -500))

    def test_duplicate_on_both_sides(self):
        with TemporaryDirectory() as directory:
            right = Path(directory) / "right.csv"
            right.write_text(
                "ref,amount,account,currency,txn_id\n"
                "B|C,7.30,A,USD,T-1\n"
                "C,12.00,A|B,USD,T-2\n"
                "C,5.00,A|B,USD,T-2\n"
                "C,-0.25,A|B,USD,T-3\n"
                "A|B,1.00,C,USD,T-4\n",
                encoding="utf-8",
            )
            reason = "Quarantine, duplicate key on both sides (2 left, 3 right)"
            self.assert_reconciliation(LEFT, right, [
                (UNIQUE_KEY, "L2", "R1", "Paired, changed amount", -5, -5),
                (REPEATED_KEY, "L1", None, reason, None, 1200),
                (REPEATED_KEY, "L3", None, reason, None, 500),
                (REPEATED_KEY, None, "R2", reason, None, -1200),
                (REPEATED_KEY, None, "R3", reason, None, -500),
                (REPEATED_KEY, None, "R4", reason, None, 25),
                (("C", "A|B"), None, "R5", "Quarantine, missing left counterpart", None, -100),
            ], (2425, 2505, -80))

            unique_ids = FIXTURES / "example1_left.csv"
            with self.assertRaisesRegex(ValueError, "duplicate txn_id 'T-2' in L2 and L3"):
                reconcile_csv(right, unique_ids)
            with self.assertRaisesRegex(ValueError, "duplicate txn_id 'T-2' in R2 and R3"):
                reconcile_csv(unique_ids, right)
