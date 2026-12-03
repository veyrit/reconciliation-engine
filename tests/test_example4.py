import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from reconciliation import reconcile_csv
from tests.test_example1 import read_records, write_reordered


FIXTURES = Path(__file__).parent / "fixtures" / "synthetic"
LEFT = FIXTURES / "example4_left.csv"
RIGHT = FIXTURES / "example4_right.csv"
KEY_FIELDS = ("account", "ref")
MISSING_REF = "Quarantine, missing ref"


def ref_and_amount(row):
    return (row.ref, row.amount_cents) if row is not None else None


class Example4Tests(unittest.TestCase):
    def assert_reconciliation(
        self, left, right, expected_outcomes, *, left_totals, right_totals, difference
    ):
        left_records = read_records(left)
        right_records = read_records(right)
        result = reconcile_csv(left, right, key_fields=KEY_FIELDS)
        actual_outcomes = [
            (
                item.txn_id, ref_and_amount(item.left), ref_and_amount(item.right),
                item.disposition, item.pair_difference_cents, item.contribution_cents,
            )
            for item in result.outcomes
        ]
        self.assertCountEqual(actual_outcomes, expected_outcomes)
        for prefix, records, rows in (
            ("L", left_records, [item.left for item in result.outcomes]),
            ("R", right_records, [item.right for item in result.outcomes]),
        ):
            self.assertCountEqual(
                [(row.ref, row.fields) for row in rows if row is not None],
                [(f"{prefix}{i}", fields) for i, fields in enumerate(records, 1)],
            )
        self.assertEqual(
            (result.left_known_subtotal_cents, result.left_coverage, result.left_total_cents),
            left_totals,
        )
        self.assertEqual(
            (result.right_known_subtotal_cents, result.right_coverage, result.right_total_cents),
            right_totals,
        )
        self.assertEqual(result.ledger_difference_cents, difference)
        if difference is not None:
            self.assertEqual(sum(item.contribution_cents for item in result.outcomes), difference)
        self.assertEqual(result.tolerance_cents, 0)

    def test_contract(self):
        self.assert_reconciliation(
            LEFT, RIGHT, [
                (("OPER", ""), ("L1", 750), None, MISSING_REF, None, 750),
                (("OPER", "R-11"), ("L2", 1000), ("R1", 1000), "Paired, equal amounts", 0, 0),
                (("OPER", ""), None, ("R2", 750), MISSING_REF, None, -750),
            ],
            left_totals=(1750, (2, 2), 1750),
            right_totals=(1750, (2, 2), 1750),
            difference=0,
        )

    def test_repeated_incomplete_rows(self):
        with TemporaryDirectory() as directory:
            left = Path(directory) / "left.csv"
            right = Path(directory) / "right.csv"
            header = "account,ref,amount,currency,memo\n"
            repeated = 'TILL,,007.5,USD,"hold, pending"\n'
            left.write_text(header + repeated * 2, encoding="utf-8")
            right.write_text(header + repeated * 2 + "TILL,,-0.25,USD,credit\n", encoding="utf-8")
            key = ("TILL", "")
            self.assert_reconciliation(
                left, right, [
                    (key, ("L1", 750), None, MISSING_REF, None, 750),
                    (key, ("L2", 750), None, MISSING_REF, None, 750),
                    (key, None, ("R1", 750), MISSING_REF, None, -750),
                    (key, None, ("R2", 750), MISSING_REF, None, -750),
                    (key, None, ("R3", -25), MISSING_REF, None, 25),
                ],
                left_totals=(1500, (2, 2), 1500),
                right_totals=(1475, (3, 3), 1475),
                difference=25,
            )

            right.write_text(header + repeated + "TILL,,,USD,unpriced\n", encoding="utf-8")
            result = reconcile_csv(left, right, key_fields=KEY_FIELDS)
            for item in result.outcomes:
                self.assertEqual((item.txn_id, item.disposition), (key, MISSING_REF))
                self.assertIsNone(item.pair_difference_cents)
            self.assertCountEqual(
                [(ref_and_amount(item.left), ref_and_amount(item.right), item.contribution_cents)
                 for item in result.outcomes],
                [(("L1", 750), None, 750), (("L2", 750), None, 750),
                 (None, ("R1", 750), -750), (None, ("R2", None), None)],
            )
            unpriced = next(item for item in result.outcomes if item.right and item.right.ref == "R2")
            self.assertEqual(unpriced.right.fields["amount"], "")
            self.assertEqual(
                [(d.side, d.ref, d.field, d.raw, d.reason) for d in unpriced.diagnostics],
                [("right", "R2", "amount", "", "missing amount")],
            )
            self.assertEqual(
                (result.left_known_subtotal_cents, result.left_coverage, result.left_total_cents),
                (1500, (2, 2), 1500),
            )
            self.assertEqual(
                (result.right_known_subtotal_cents, result.right_coverage, result.right_total_cents),
                (750, (1, 2), None),
            )
            self.assertIsNone(result.ledger_difference_cents)

    def test_missing_account_and_both_components(self):
        with TemporaryDirectory() as directory:
            left = Path(directory) / "left.csv"
            right = Path(directory) / "right.csv"
            left_text = (
                "account,ref,amount,currency\n"
                ",R-2,-1.25,USD\n"
                ",,0.00,USD\n"
            )
            right_text = (
                "account,ref,amount,currency\n"
                ",,2.00,USD\n"
                ",R-2,-1.25,USD\n"
            )
            left.write_text(left_text, encoding="utf-8")
            right.write_text(right_text, encoding="utf-8")
            missing_account = "Quarantine, missing account"
            missing_both = "Quarantine, missing account and ref"
            incomplete = [
                (("", "R-2"), ("L1", -125), None, missing_account, None, -125),
                (("", ""), ("L2", 0), None, missing_both, None, 0),
                (("", ""), None, ("R1", 200), missing_both, None, -200),
                (("", "R-2"), None, ("R2", -125), missing_account, None, 125),
            ]
            self.assert_reconciliation(
                left, right, incomplete,
                left_totals=(-125, (2, 2), -125),
                right_totals=(75, (2, 2), 75),
                difference=-200,
            )

            left.write_text(left_text + "OPS,R-2,,USD\n", encoding="utf-8")
            right.write_text(right_text + "OPS,R-2,0.50,USD\n", encoding="utf-8")
            linked = (
                ("OPS", "R-2"), ("L3", None), ("R3", 50),
                "Linked exception, missing left amount", None, None,
            )
            self.assert_reconciliation(
                left, right, [*incomplete, linked],
                left_totals=(-125, (2, 3), None),
                right_totals=(125, (3, 3), 125),
                difference=None,
            )

            right.write_text("ref,amount,currency\nR-2,-1.25,USD\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "right input .*: missing required header 'account'"):
                reconcile_csv(left, right, key_fields=KEY_FIELDS)

    def test_reordered_mixed_keys(self):
        with TemporaryDirectory() as directory:
            left = Path(directory) / "left.csv"
            right = Path(directory) / "right.csv"
            left.write_bytes(LEFT.read_bytes() + b"OPER,R-11,1.25,USD\nOPER,R-12,4.53,USD\n")
            right.write_bytes(RIGHT.read_bytes() + b"OPER,R-12,4.50,USD\n")
            moved_left = Path(directory) / "moved_left.csv"
            moved_right = Path(directory) / "moved_right.csv"
            write_reordered(left, moved_left, ("amount", "account", "currency", "ref"), (2, 3, 0, 1))
            write_reordered(right, moved_right, ("ref", "currency", "amount", "account"), (1, 2, 0))

            duplicate = "Quarantine, duplicate key on left (2 left, 1 right)"
            for left_path, right_path, left_refs, right_refs in (
                (left, right, ("L1", "L2", "L3", "L4"), ("R1", "R2", "R3")),
                (moved_left, moved_right, ("L3", "L4", "L1", "L2"), ("R3", "R1", "R2")),
            ):
                with self.subTest(left=left_path.name, right=right_path.name):
                    missing_left, first_left, second_left, paired_left = left_refs
                    duplicate_right, missing_right, paired_right = right_refs
                    self.assert_reconciliation(
                        left_path, right_path, [
                            (("OPER", ""), (missing_left, 750), None, MISSING_REF, None, 750),
                            (("OPER", ""), None, (missing_right, 750), MISSING_REF, None, -750),
                            (("OPER", "R-11"), (first_left, 1000), None, duplicate, None, 1000),
                            (("OPER", "R-11"), (second_left, 125), None, duplicate, None, 125),
                            (("OPER", "R-11"), None, (duplicate_right, 1000), duplicate, None, -1000),
                            (("OPER", "R-12"), (paired_left, 453), (paired_right, 450),
                             "Paired, changed amount", 3, 3),
                        ],
                        left_totals=(2328, (4, 4), 2328),
                        right_totals=(2200, (3, 3), 2200),
                        difference=128,
                    )
