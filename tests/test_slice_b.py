import csv
import unittest
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from reconciliation import reconcile_csv


MONEY_HEADERS = ("txn_id", "amount", "currency")
DATE_HEADERS = (*MONEY_HEADERS, "posted_on")


def write_csv(path, headers, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(headers)
        writer.writerows(rows)


class SliceBTests(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.left = directory / "left.csv"
        self.right = directory / "right.csv"

    def run_case(self, left, right, headers=MONEY_HEADERS, **settings):
        write_csv(self.left, headers, left)
        write_csv(self.right, headers, right)
        result = reconcile_csv(self.left, self.right, **settings)
        for side, prefix, records in (("left", "L", left), ("right", "R", right)):
            rows = [getattr(item, side) for item in result.outcomes]
            self.assertCountEqual(
                [(row.ref, row.fields) for row in rows if row is not None],
                [(f"{prefix}{i}", dict(zip(headers, record, strict=True)))
                 for i, record in enumerate(records, 1)],
            )
        for item in result.outcomes:
            for issue in item.diagnostics:
                self.assertIn(issue.side, ("left", "right"))
                row = getattr(item, issue.side)
                self.assertIsNotNone(row)
                self.assertEqual((issue.ref, issue.raw), (row.ref, row.fields[issue.field]))
        return result

    def assert_pair(self, item, status, difference):
        self.assertEqual(item.left.fields["txn_id"], item.txn_id)
        self.assertEqual(item.right.fields["txn_id"], item.txn_id)
        self.assertEqual(
            (item.amount_status, item.pair_difference_cents, item.contribution_cents),
            (status, difference, difference),
        )
        if item.diagnostics:
            self.assertTrue(item.disposition.startswith("Linked exception"), item.disposition)

    def assert_issues(self, item, *expected, currency_mismatch=False):
        issues = [(d.ref, d.field, d.reason) for d in item.diagnostics]
        self.assertCountEqual([i for i in issues if i[2] != "currency mismatch"], expected)
        mismatches = [field for _, field, reason in issues if reason == "currency mismatch"]
        self.assertEqual(bool(mismatches), currency_mismatch)
        for field in mismatches:
            self.assertEqual(field, "currency")

    def assert_totals(self, result, left, right, net):
        self.assertEqual(
            (result.left_known_subtotal_cents, result.left_coverage, result.left_total_cents), left
        )
        self.assertEqual(
            (result.right_known_subtotal_cents, result.right_coverage, result.right_total_cents), right
        )
        self.assertEqual(result.ledger_difference_cents, net)
        if net is not None:
            self.assertEqual(sum(item.contribution_cents for item in result.outcomes), net)

    def test_example9(self):
        left = [("TX-901", "10.00", "USD", "2026-04-31"), ("TX-902", "5.00", "USD", "2026-05-01")]
        right = [("TX-901", "10.00", "USD", "2026-04-30"), left[1]]
        result = self.run_case(left, right, DATE_HEADERS, date_fields=("posted_on",))
        pairs = {item.txn_id: item for item in result.outcomes}
        bad, good = pairs["TX-901"], pairs["TX-902"]
        self.assert_issues(bad, ("L1", "posted_on", "invalid date"))
        self.assertEqual(bad.date_comparisons, {"posted_on": None})
        self.assert_pair(bad, "equal", 0)
        self.assert_issues(good)
        self.assertEqual(good.date_comparisons, {"posted_on": True})
        self.assertEqual(good.disposition, "Paired, equal amounts")
        self.assert_pair(good, "equal", 0)
        self.assert_totals(result, (1500, (2, 2), 1500), (1500, (2, 2), 1500), 0)

    def test_leap_day_bad_right_date_and_independent_comparisons(self):
        left = [("A", "2.34", "USD", "2024-02-29", "2026-05-01"),
                ("B", "-1.00", "USD", "2024-02-29", "2024-03-01")]
        right = [("B", "-1.02", "USD", "2024-02-29", "2024-03-02"),
                 ("A", "2.37", "USD", "2023-02-29", "2026-05-02")]
        result = self.run_case(left, right, (*DATE_HEADERS, "settled_on"),
                               date_fields=("settled_on", "posted_on"), tolerance_cents=2)
        pairs = {item.txn_id: item for item in result.outcomes}
        self.assert_issues(pairs["A"], ("R2", "posted_on", "invalid date"))
        self.assertEqual(pairs["A"].date_comparisons, {"posted_on": None, "settled_on": False})
        self.assert_pair(pairs["A"], "outside tolerance", -3)
        self.assert_issues(pairs["B"])
        self.assertEqual(pairs["B"].date_comparisons, {"posted_on": True, "settled_on": False})
        self.assert_pair(pairs["B"], "within tolerance", 2)
        self.assert_totals(result, (134, (2, 2), 134), (135, (2, 2), 135), -1)

    def test_date_requires_entire_ascii_calendar_text(self):
        invalid = ("", "20260501", "2026-W18-5", "２０２６-０５-０１", "2026-5-01",
                   "2026-05-01\n", " 2026-05-01", "2026-05-01T00:00:00", "0000-01-01")
        left = [(str(i), "1", "USD", raw) for i, raw in enumerate(invalid, 1)]
        right = [(key, "1", "USD", "2026-05-01") for key, *_ in left]
        result = self.run_case(left, right, DATE_HEADERS, date_fields=("posted_on",))
        for item in result.outcomes:
            with self.subTest(raw=item.left.fields["posted_on"]):
                self.assert_issues(item, (item.left.ref, "posted_on", "invalid date"))
                self.assertEqual(item.date_comparisons, {"posted_on": None})
                self.assert_pair(item, "equal", 0)

    def test_undeclared_date_is_an_ordinary_extra_field(self):
        result = self.run_case([("A", "2", "USD", "not a date")],
                               [("A", "1", "USD", "")], DATE_HEADERS)
        item, = result.outcomes
        self.assert_issues(item)
        self.assertEqual(item.date_comparisons, {})
        self.assertEqual(item.disposition, "Paired, changed amount")
        self.assert_pair(item, "outside tolerance", 100)

    def test_declared_date_header_is_required_on_each_side(self):
        write_csv(self.left, DATE_HEADERS, [("A", "bad", "USD", "2026-04-31")])
        write_csv(self.right, MONEY_HEADERS, [("A", "1", "USD")])
        for left, right, side in ((self.left, self.right, "right"), (self.right, self.left, "left")):
            with self.subTest(side=side):
                with self.assertRaises(ValueError) as error:
                    reconcile_csv(left, right, date_fields=("posted_on",))
                expected = f"{side} input {self.right}: missing required header 'posted_on'"
                self.assertEqual(str(error.exception), expected)

    def test_example10_at_two_cents_and_swapped(self):
        left = [("TX-1001", "10.00", "USD"), ("TX-1002", "20.00", "USD"),
                ("TX-1003", "30.00", "USD"), ("TX-1004", "40.00", "USD")]
        right = [("TX-1001", "9.99", "USD"), ("TX-1002", "20.02", "USD"),
                 ("TX-1003", "29.97", "USD"), ("TX-1004", "40.00", "USD")]
        expected = {"TX-1001": ("within tolerance", 1), "TX-1002": ("within tolerance", -2),
                    "TX-1003": ("outside tolerance", 3), "TX-1004": ("equal", 0)}
        for first, second, sign, totals in ((left, right, 1, (10000, 9998)),
                                            (right, left, -1, (9998, 10000))):
            with self.subTest(sign=sign):
                result = self.run_case(first, second, tolerance_cents=2)
                self.assertEqual(result.tolerance_cents, 2)
                for item in result.outcomes:
                    status, difference = expected[item.txn_id]
                    self.assert_pair(item, status, sign * difference)
                    self.assert_issues(item)
                self.assert_totals(result, (totals[0], (4, 4), totals[0]),
                                   (totals[1], (4, 4), totals[1]), sign * 2)

    def test_invalid_tolerance_settings(self):
        for path in (self.left, self.right):
            write_csv(path, MONEY_HEADERS, [("A", "1", "USD")])
        for setting in (-1, 0.5, Decimal("1.01")):
            with self.subTest(tolerance=setting), self.assertRaisesRegex(ValueError, "tolerance"):
                reconcile_csv(self.left, self.right, tolerance_cents=setting)

    def test_six_key_step20_profile_at_default_and_one_cent(self):
        left = [("A", "012.0", "USD"), ("B", "-0.50", "USD"), ("C", "1.230", "USD"),
                ("D", "2.00", "USD"), ("E", "3.00", "EUR"), ("F", "4.00", "")]
        right = [("A", "12.00", "USD"), ("B", "-0.51", "USD"), ("C", "1.23", "USD"),
                 ("D", "2.00", "EUR"), ("E", "3.00", "EUR"), ("F", "4.00", "USD")]
        for settings, tolerance, status in (({}, 0, "outside tolerance"),
                                            ({"tolerance_cents": 1}, 1, "within tolerance")):
            with self.subTest(tolerance=tolerance):
                result = self.run_case(left, right, **settings)
                self.assertEqual(result.tolerance_cents, tolerance)
                self.assertEqual(len(result.outcomes), 6)
                pairs = {item.txn_id: item for item in result.outcomes}
                self.assert_pair(pairs["A"], "equal", 0)
                self.assert_pair(pairs["B"], status, 1)
                self.assert_issues(pairs["A"])
                self.assert_issues(pairs["B"])
                self.assert_issues(pairs["C"], ("L3", "amount", "excess precision"))
                self.assert_issues(pairs["D"], ("R4", "currency", "unsupported currency"),
                                   currency_mismatch=True)
                self.assert_issues(pairs["E"], ("L5", "currency", "unsupported currency"),
                                   ("R5", "currency", "unsupported currency"))
                self.assert_issues(pairs["F"], ("L6", "currency", "missing currency"))
                for key in ("C", "D", "E", "F"):
                    self.assert_pair(pairs[key], None, None)
                self.assert_totals(result, (1350, (3, 6), None), (1672, (4, 6), None), None)

    def test_exact_amounts(self):
        cases = [("12", 1200), ("12.0", 1200), ("012.00", 1200), ("-0.50", -50),
                 ("-0.00", 0), ("0", 0), ("-0012.3", -1230),
                 ("123456789012345678901234567890.01", 12345678901234567890123456789001)]
        left = [(str(i), raw, "USD") for i, (raw, _) in enumerate(cases)]
        right = [(key, "0.00", "USD") for key, *_ in left]
        result = self.run_case(left, right)
        for item in result.outcomes:
            cents = cases[int(item.txn_id)][1]
            self.assertEqual(item.left.amount_cents, cents)
            self.assert_pair(item, "equal" if cents == 0 else "outside tolerance", cents)
            self.assert_issues(item)
        total = sum(cents for _, cents in cases)
        coverage = (len(cases), len(cases))
        self.assert_totals(result, (total, coverage, total), (0, coverage, 0), total)

    def test_missing_invalid_and_excess_precision_amounts(self):
        invalid = (" ", " 12", "12 ", "+12", ".50", "12.", "1,234.50", "$12", "1e2", "１２",
                   "12\n", "−12", "1.23０", " 1.230")
        excess = ("1.230", "1.235", "-01.0000")
        cases = [("", "missing amount"), *((raw, "invalid amount text") for raw in invalid),
                 *((raw, "excess precision") for raw in excess)]
        left = [(str(i), raw, "USD") for i, (raw, _) in enumerate(cases)]
        right = [(key, "0.01", "USD") for key, *_ in left]
        result = self.run_case(left, right)
        for item in result.outcomes:
            with self.subTest(raw=item.left.fields["amount"]):
                self.assertIsNone(item.left.amount_cents)
                self.assert_pair(item, None, None)
                self.assert_issues(item, (item.left.ref, "amount", cases[int(item.txn_id)][1]))
        count = len(cases)
        self.assert_totals(result, (0, (0, count), None), (count, (count, count), count), None)

    def test_independent_issues_on_linked_pairs(self):
        left = [("A", "+1", "usd", "2026-04-31"), ("B", "", "USD", "2024-02-29"),
                ("C", "-1", "USD", "2026-05-01"), ("D", "", "USD", "2026-05-01")]
        right = [("A", "1.235", " USD ", "2026-04-30"), ("B", "", "USD", "2024-03-01"),
                 ("C", "-1.05", "USD", "2026-05-01"), ("D", "2.00", "USD", "2026-04-31")]
        result = self.run_case(left, right, DATE_HEADERS, date_fields=("posted_on",))
        pairs = {item.txn_id: item for item in result.outcomes}
        self.assert_pair(pairs["A"], None, None)
        self.assertEqual(pairs["A"].date_comparisons, {"posted_on": None})
        self.assert_issues(
            pairs["A"], ("L1", "amount", "invalid amount text"), ("R1", "amount", "excess precision"),
            ("L1", "currency", "unsupported currency"), ("R1", "currency", "unsupported currency"),
            ("L1", "posted_on", "invalid date"), currency_mismatch=True,
        )
        self.assert_pair(pairs["B"], None, None)
        self.assertEqual(pairs["B"].date_comparisons, {"posted_on": False})
        self.assert_issues(pairs["B"], ("L2", "amount", "missing amount"),
                           ("R2", "amount", "missing amount"))
        self.assert_pair(pairs["C"], "outside tolerance", 5)
        self.assert_issues(pairs["C"])
        self.assert_pair(pairs["D"], None, None)
        self.assertEqual(pairs["D"].disposition, "Linked exception, missing left amount")
        self.assertEqual(pairs["D"].date_comparisons, {"posted_on": None})
        self.assert_issues(pairs["D"], ("L4", "amount", "missing amount"),
                           ("R4", "posted_on", "invalid date"))
        self.assert_totals(result, (-100, (1, 4), None), (95, (2, 4), None), None)

    def test_unpriced_one_sided_duplicate_and_incomplete_quarantines(self):
        headers = ("account", "ref", "amount", "currency", "posted_on")
        day = "2024-02-29"
        left = [("OPS", "left", "?", "", "bad"), ("OPS", "dup", "", "USD", day),
                ("OPS", "dup", "2.00", "USD", day), ("OPS", " ", "3", "EUR", day)]
        right = [("OPS", "right", "1.235", "USD", day), ("OPS", "dup", "-0.25", "USD", day),
                 ("OPS", "dup", "-1.00", "usd", day), ("OPS", "", " +1", " ", day)]
        result = self.run_case(left, right, headers, key_fields=("account", "ref"),
                               date_fields=("posted_on",))
        duplicate = "Quarantine, duplicate key on both sides (2 left, 2 right)"
        missing = "Quarantine, missing ref"
        expected = {
            "L1": ("Quarantine, missing right counterpart", None, [
                ("amount", "invalid amount text"), ("currency", "missing currency"),
                ("posted_on", "invalid date"),
            ]),
            "R1": ("Quarantine, missing left counterpart", None, [("amount", "excess precision")]),
            "L2": (duplicate, None, [("amount", "missing amount")]),
            "L3": (duplicate, 200, []), "R2": (duplicate, 25, []),
            "R3": (duplicate, None, [("currency", "unsupported currency")]),
            "L4": (missing, None, [("currency", "unsupported currency")]),
            "R4": (missing, None, [("amount", "invalid amount text"),
                                   ("currency", "unsupported currency")]),
        }
        self.assertEqual(len(result.outcomes), 8)
        for item in result.outcomes:
            self.assertNotEqual(item.left is None, item.right is None)
            row = item.left or item.right
            with self.subTest(ref=row.ref):
                disposition, contribution, issues = expected[row.ref]
                self.assertEqual(item.txn_id, (row.fields["account"], row.fields["ref"]))
                self.assertEqual(item.disposition, disposition)
                self.assertEqual(item.contribution_cents, contribution)
                self.assertIsNone(item.pair_difference_cents)
                self.assertIsNone(item.amount_status)
                self.assertEqual(item.date_comparisons, {"posted_on": None})
                self.assert_issues(item, *((row.ref, field, reason) for field, reason in issues))
        self.assert_totals(result, (200, (1, 4), None), (-25, (1, 4), None), None)
