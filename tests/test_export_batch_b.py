import csv
import json
import unittest
from contextlib import closing
from dataclasses import replace
from datetime import date
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from openpyxl import load_workbook

from reconciliation import reconcile_csv
from reconciliation.core import Reconciliation, compare_rows
from reconciliation.csv_input import read_ledger
from reconciliation.export import write_export
from tests.test_export import MANIFEST, WORKBOOK
from tests.test_slice_a import CHANGED, COMPOSITE_KEY, EQUAL, NO_LEFT, NO_RIGHT


ID = ("txn_id",)
MONEY = (*ID, "amount", "currency")
DATED = (*MONEY, "posted_on")
DAY = "2026-05-01"
LINKED = "Linked exception"
OUTCOME = ("disposition", "left_ref", "right_ref", "pair_difference_cents",
           "contribution_cents", "amount_status")
ISSUE = ("side", "source_ref", "field", "raw_value", "reason")
DATES = ("left_ref", "right_ref", "field", "equal")


def ledger(headers, *rows):
    stream = StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(headers)
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def date_declaration_ledgers(keys):
    headers = (*keys, "amount", "currency", "a", "b")
    # Even the monetary fields contain calendar dates. Reusing a field as a
    # date would leave the populated fixture's existing diagnostics intact.
    return ledger(headers), ledger(headers, (DAY,) * len(headers))


def invalid_date_declarations(keys):
    return ("", "ab", ["a", "b", "a"], *(("a", name) for name in (*keys, "amount", "currency")))


def decoded(data):
    reader = csv.DictReader(StringIO(data.decode("utf-8"), newline=""))
    return reader.fieldnames, list(reader)


def expected_outcome(key, disposition, left, right, difference, contribution, status, dates):
    return {
        "key": [key] if isinstance(key, str) else list(key),
        "disposition": disposition, "left_ref": left, "right_ref": right,
        "pair_difference_cents": difference, "contribution_cents": contribution,
        "amount_status": status, "date_comparisons": dates,
    }


def pair(key, left, right, disposition, cents, status, **dates):
    return expected_outcome(key, disposition, left, right, cents, cents, status, dates)


def quarantine(key, ref, disposition, cents, **dates):
    left, right = (ref, None) if ref.startswith("L") else (None, ref)
    return expected_outcome(key, disposition, left, right, None, cents, None, dates)


def canonical(record):
    # JSON distinguishes boolean, integer and null even where Python equality does not.
    return json.dumps(record, sort_keys=True)


class BatchBExportTests(unittest.TestCase):
    def reconcile(self, left, right, **settings):
        self.parent = Path(self.enterContext(TemporaryDirectory()))
        self.left, self.right = self.parent / "left.csv", self.parent / "right.csv"
        self.destination = self.parent / "export"
        self.originals = left, right
        self.settings = settings
        self.left.write_bytes(left)
        self.right.write_bytes(right)
        return reconcile_csv(self.left, self.right, **settings)

    def assert_files(self, left, right, *, published=False):
        expected = {self.left, self.right}
        if published:
            expected.add(self.destination)
            self.assertEqual({p.name for p in self.destination.iterdir()}, {WORKBOOK, MANIFEST})
        self.assertEqual(set(self.parent.iterdir()), expected)
        self.assertEqual((self.left.read_bytes(), self.right.read_bytes()), (left, right))

    def publish(self, left, right, **settings):
        result = self.reconcile(left, right, **settings)
        write_export(result, self.destination, profile="full")
        self.assert_files(left, right, published=True)

    def replace_inputs(self, left, right):
        for path, data in ((self.left, left), (self.right, right)):
            replacement = path.with_suffix(".next")
            replacement.write_bytes(data)
            replacement.replace(path)

    def assert_sheet(self, sheet, header, rows):
        actual_header, *actual_rows = sheet.values

        def xlsx_values(row):
            return tuple(None if v == "" else v for v in row)

        self.assertEqual(actual_header, xlsx_values(header), sheet.title)
        self.assertCountEqual(
            list(map(canonical, actual_rows)), [canonical(xlsx_values(row)) for row in rows],
            sheet.title,
        )
        for cells in sheet.rows:
            for cell in cells:
                if cell.value is not None:
                    self.assertEqual(cell.data_type, {str: "s", int: "n", bool: "b"}[type(cell.value)],
                                     f"{sheet.title} {cell.coordinate}")

    def assert_export(self, outcomes, diagnostics=(), *, left, right, metadata=("side", "source_ref")):
        """left and right give the expected (known USD cents, usable row count)."""
        # Source values, declared orders and hashes come from the original synthetic CSVs.
        # The other expected records and usable cents are hand-specified by each case.
        (left_headers, left_rows), (right_headers, right_rows) = map(decoded, self.originals)
        keys = self.settings.get("key_fields", ID)
        dates = self.settings.get("date_fields", ())
        headers = [*left_headers, *(name for name in right_headers if name not in left_headers)]
        sources = [
            (side, f"{prefix}{i}", *(row.get(name) for name in headers))
            for side, prefix, rows in (("left", "L", left_rows), ("right", "R", right_rows))
            for i, row in enumerate(rows, 1)
        ]
        left_total = left[0] if left[1] == len(left_rows) else None
        right_total = right[0] if right[1] == len(right_rows) else None
        net = None if left_total is None or right_total is None else left_total - right_total
        summary = {
            "currency": "USD", "tolerance_cents": self.settings.get("tolerance_cents", 0),
            "left_total_cents": left_total, "right_total_cents": right_total, "ledger_difference_cents": net,
            "left_row_count": len(left_rows), "right_row_count": len(right_rows),
            "outcome_count": len(outcomes), "left_known_subtotal_cents": left[0],
            "right_known_subtotal_cents": right[0], "left_usable_row_count": left[1],
            "right_usable_row_count": right[1],
        }
        sheets = {
            "Summary": (("metric", "value"), summary.items()),
            "Outcomes": ((*keys, *OUTCOME), [
                (*o["key"], *(o[name] for name in OUTCOME)) for o in outcomes
            ]),
            "Source rows": ((*metadata, *headers), sources),
            "Diagnostics": (ISSUE, diagnostics),
            "Date comparisons": (DATES, [
                (o["left_ref"], o["right_ref"], name, o["date_comparisons"][name])
                for o in outcomes for name in dates
            ]),
        }
        path = self.destination / WORKBOOK
        with closing(load_workbook(path, data_only=False)) as book:
            self.assertCountEqual(book.sheetnames, sheets.keys())
            for name, (header, rows) in sheets.items():
                self.assert_sheet(book[name], header, rows)

        manifest = json.loads((self.destination / MANIFEST).read_text(encoding="utf-8"))
        for name, expected in (("outcomes", outcomes), ("diagnostics", [
            dict(zip(ISSUE, values, strict=True)) for values in diagnostics
        ])):
            records = manifest.pop(name)
            self.assertIsInstance(records, list)
            self.assertCountEqual(list(map(canonical, records)), list(map(canonical, expected)), name)
        expected = {
            "schema_version": 4, "key_fields": list(keys), "date_fields": list(dates),
            "source_headers": {"left": left_headers, "right": right_headers},
            "source_metadata_columns": dict(zip(("side", "source_ref"), metadata, strict=True)),
            "inputs": {side: {"sha256": sha256(data).hexdigest()}
                       for side, data in zip(("left", "right"), self.originals, strict=True)},
            "workbook": {"filename": WORKBOOK, "sha256": sha256(path.read_bytes()).hexdigest()},
            "summary": summary,
        }
        self.assertEqual(canonical(manifest), canonical(expected))

    def assert_rejected(self, result, message=""):
        with TemporaryDirectory() as directory:
            parent = Path(directory)
            with self.assertRaisesRegex(ValueError, message):
                write_export(result, parent / "export", profile="full")
            self.assertEqual(list(parent.iterdir()), [])
        self.assert_files(*self.originals)

    def test_csv_readers_reject_invalid_date_declarations(self):
        for keys in (ID, COMPOSITE_KEY):
            for count, data in enumerate(date_declaration_ledgers(keys)):
                self.reconcile(data, data, key_fields=keys)
                for reader, args in ((read_ledger, (self.left, "left")),
                                     (reconcile_csv, (self.left, self.right))):
                    for fields in (*invalid_date_declarations(keys), None, 17, (1,), (["a"],)):
                        with self.subTest(reader=reader.__name__, keys=keys, rows=count, fields=fields):
                            with self.assertRaises((ValueError, TypeError)) as caught:
                                reader(*args, key_fields=keys, date_fields=fields)
                            self.assertIsInstance(caught.exception, ValueError)
                            self.assertRegex(str(caught.exception), r"date[_ ]fields")
                            self.assert_files(data, data)

    def test_full_export_rejects_invalid_held_date_declarations(self):
        for keys in (ID, COMPOSITE_KEY):
            for count, data in enumerate(date_declaration_ledgers(keys)):
                result = self.reconcile(data, data, key_fields=keys)
                for fields in invalid_date_declarations(keys):
                    with self.subTest(keys=keys, rows=count, fields=fields):
                        # Supply the row maps the old reader could produce by
                        # iterating these names. Only the declaration is invalid.
                        dates = dict.fromkeys(fields, date.fromisoformat(DAY))
                        outcomes = tuple(replace(
                            item, left=replace(item.left, dates=dates), right=replace(item.right, dates=dates),
                            date_comparisons=dict.fromkeys(dates, True),
                        ) for item in result.outcomes)
                        self.assert_rejected(replace(result, outcomes=outcomes, date_fields=fields),
                                             r"date[_ ]fields")
                for fields in (17, (1,), (["a"],), {"a"}):
                    with self.subTest(keys=keys, rows=count, fields=fields):
                        self.assert_rejected(replace(result, date_fields=fields), r"date[_ ]fields")

    def test_ordered_date_declarations_keep_exact_optional_names_and_diagnostics(self):
        headers = (*DATED, *COMPOSITE_KEY, "", " posted_on ")
        left = ledger(headers, (DAY, "1", "USD", DAY, DAY, DAY, DAY, "2026-04-31"))
        right = ledger(headers, (DAY, "1", "USD", "2026-05-02", DAY, DAY, DAY, DAY))
        for keys, inactive in ((ID, COMPOSITE_KEY), (COMPOSITE_KEY, ID)):
            key = DAY if keys == ID else (DAY, DAY)
            ordered = (" posted_on ", "", *inactive, "posted_on")
            for fields in ([], (), list(ordered), ordered):
                with self.subTest(keys=keys, fields=fields):
                    result = self.reconcile(left, right, key_fields=keys, date_fields=fields)
                    self.assertEqual(result.date_fields, tuple(fields))
                    row, = read_ledger(self.left, "left", keys, fields)
                    self.assertEqual(tuple(row.dates), tuple(fields))
                    self.assertEqual(row, result.outcomes[0].left)
                    comparisons = dict.fromkeys(fields, True)
                    issues = []
                    if fields:
                        comparisons.update({" posted_on ": None, "posted_on": False})
                        issues.append(("left", "L1", " posted_on ", "2026-04-31", "invalid date"))
                    write_export(replace(result, date_fields=fields), self.destination, profile="full")
                    self.assert_export([pair(key, "L1", "R1", LINKED if issues else EQUAL, 0, "equal",
                                             **comparisons)], issues, left=(100, 1), right=(100, 1))
                    self.assert_files(left, right, published=True)

    def test_missing_date_header_and_missing_held_provenance(self):
        data = ledger(MONEY)
        result = self.reconcile(data, data, date_fields=[])
        missing = "missing required header 'posted_on'"
        for reader, args in ((read_ledger, (self.left, "left")), (reconcile_csv, (self.left, self.right))):
            with self.subTest(reader=reader.__name__), self.assertRaisesRegex(ValueError, missing):
                reader(*args, date_fields=("posted_on",))
        self.assert_rejected(replace(result, date_fields=("posted_on",)), missing)
        self.assert_rejected(replace(result, date_fields=None), "original date fields")
        write_export(result, self.destination, profile="full")
        self.assert_export([], left=(0, 0), right=(0, 0))
        self.assert_files(data, data, published=True)

    def test_example9_and_swapped_invalid_date(self):
        left = ledger(DATED, ("TX-901", "10.00", "USD", "2026-04-31"), ("TX-902", "5.00", "USD", DAY))
        right = left.replace(b"2026-04-31", b"2026-04-30")
        for first, second, side, ref in ((left, right, "left", "L1"), (right, left, "right", "R1")):
            with self.subTest(side=side):
                self.publish(first, second, date_fields=("posted_on",))
                self.assert_export([
                    pair("TX-901", "L1", "R1", LINKED, 0, "equal", posted_on=None),
                    pair("TX-902", "L2", "R2", EQUAL, 0, "equal", posted_on=True),
                ], [(side, ref, "posted_on", "2026-04-31", "invalid date")],
                    left=(1500, 2), right=(1500, 2))

    def test_multiple_dates_reordered_rows_and_declaration(self):
        headers = (*DATED, "settled_on")
        left = ledger(headers, ("A", "2.34", "USD", "2024-02-29", DAY),
                      ("B", "-1.00", "USD", DAY, DAY))
        right = ledger(headers, ("B", "-1.02", "USD", "2026-05-02", DAY),
                       ("A", "2.37", "USD", "2023-02-29", "2026-05-02"))
        self.publish(left, right, date_fields=("settled_on", "posted_on"), tolerance_cents=2)
        self.assert_export([
            pair("A", "L1", "R2", LINKED, -3, "outside tolerance", settled_on=False, posted_on=None),
            pair("B", "L2", "R1", CHANGED, 2, "within tolerance", settled_on=True, posted_on=False),
        ], [("right", "R2", "posted_on", "2023-02-29", "invalid date")],
            left=(134, 2), right=(135, 2))

        headers = (*MONEY, "=due", "#N/A", "")
        left = ledger(headers, ("A", "0", "USD", "=A1", DAY, DAY))
        right = ledger(headers, ("A", "0", "USD", DAY, "2026-05-02", DAY))
        self.publish(left, right, date_fields=("", "#N/A", "=due"))
        self.assert_export([
            pair("A", "L1", "R1", LINKED, 0, "equal", **{"": True, "#N/A": False, "=due": None}),
        ], [("left", "L1", "=due", "=A1", "invalid date")], left=(0, 1), right=(0, 1))

    def test_example10_and_swapped_tolerance(self):
        keys = ("TX-1001", "TX-1002", "TX-1003", "TX-1004")
        left = ledger(MONEY, *zip(keys, ("10.00", "20.00", "30.00", "40.00"), ("USD",) * 4))
        right = ledger(MONEY, *zip(keys, ("9.99", "20.02", "29.97", "40.00"), ("USD",) * 4))
        for first, second, sign, totals in ((left, right, 1, (10000, 9998)),
                                            (right, left, -1, (9998, 10000))):
            with self.subTest(sign=sign):
                self.publish(first, second, tolerance_cents=2)
                self.assert_export([
                    pair(keys[0], "L1", "R1", CHANGED, sign, "within tolerance"),
                    pair(keys[1], "L2", "R2", CHANGED, -2 * sign, "within tolerance"),
                    pair(keys[2], "L3", "R3", CHANGED, 3 * sign, "outside tolerance"),
                    pair(keys[3], "L4", "R4", EQUAL, 0, "equal"),
                ], left=(totals[0], 4), right=(totals[1], 4))

    def test_step20_all_six_keys_at_default_and_one_cent(self):
        left = ledger(MONEY, ("A", "012.0", "USD"), ("B", "-0.50", "USD"), ("C", "1.230", "USD"),
                      ("D", "2.00", "USD"), ("E", "3.00", "EUR"), ("F", "4.00", ""))
        right = ledger(MONEY, ("A", "12.00", "USD"), ("B", "-0.51", "USD"), ("C", "1.23", "USD"),
                       ("D", "2.00", "EUR"), ("E", "3.00", "EUR"), ("F", "4.00", "USD"))
        for settings, status in (({}, "outside tolerance"), ({"tolerance_cents": 1}, "within tolerance")):
            with self.subTest(status=status):
                self.publish(left, right, **settings)
                self.assert_export([
                    pair("A", "L1", "R1", EQUAL, 0, "equal"),
                    pair("B", "L2", "R2", CHANGED, 1, status),
                    *(pair(key, f"L{i}", f"R{i}", LINKED, None, None)
                      for i, key in enumerate("CDEF", 3)),
                ], [
                    ("left", "L3", "amount", "1.230", "excess precision"),
                    ("right", "R4", "currency", "EUR", "unsupported currency"),
                    ("left", "L4", "currency", "USD", "currency mismatch"),
                    ("right", "R4", "currency", "EUR", "currency mismatch"),
                    ("left", "L5", "currency", "EUR", "unsupported currency"),
                    ("right", "R5", "currency", "EUR", "unsupported currency"),
                    ("left", "L6", "currency", "", "missing currency"),
                ], left=(1350, 3), right=(1672, 4))

    def test_all_diagnostic_reasons_on_each_side_and_key_shape(self):
        for keys in (ID, COMPOSITE_KEY):
            with self.subTest(keys=keys):
                prefix = () if keys == ID else ("OPS|1",)
                headers = (*keys, "amount", "currency", "posted_on")
                left = ledger(headers, (*prefix, "A", "=1+1", "EUR", "bad"),
                              (*prefix, "B", "", "", DAY), (*prefix, "C", "1.000", "USD", DAY),
                              (*prefix, "D", "-0.25", "USD", "bad"), (*prefix, "E", "", "USD", DAY),
                              (*prefix, "F", "-0.00", "USD", DAY))
                right = ledger(headers, (*prefix, "A", "1.230", " USD ", "#N/A"),
                               (*prefix, "B", "", "", DAY), (*prefix, "C", "#N/A", "USD", DAY),
                               (*prefix, "D", "-0.26", "USD", DAY), (*prefix, "E", "-0.02", "USD", DAY),
                               (*prefix, "F", "", "USD", DAY))
                self.publish(left, right, key_fields=keys, date_fields=("posted_on",))
                self.assert_export([
                    pair((*prefix, "A"), "L1", "R1", LINKED, None, None, posted_on=None),
                    pair((*prefix, "B"), "L2", "R2", LINKED, None, None, posted_on=True),
                    pair((*prefix, "C"), "L3", "R3", LINKED, None, None, posted_on=True),
                    pair((*prefix, "D"), "L4", "R4", LINKED, 1, "outside tolerance", posted_on=None),
                    pair((*prefix, "E"), "L5", "R5", "Linked exception, missing left amount",
                         None, None, posted_on=True),
                    pair((*prefix, "F"), "L6", "R6", "Linked exception, missing right amount",
                         None, None, posted_on=True),
                ], [
                    ("left", "L1", "amount", "=1+1", "invalid amount text"),
                    ("right", "R1", "amount", "1.230", "excess precision"),
                    ("left", "L1", "currency", "EUR", "unsupported currency"),
                    ("right", "R1", "currency", " USD ", "unsupported currency"),
                    ("left", "L1", "currency", "EUR", "currency mismatch"),
                    ("right", "R1", "currency", " USD ", "currency mismatch"),
                    ("left", "L1", "posted_on", "bad", "invalid date"),
                    ("right", "R1", "posted_on", "#N/A", "invalid date"),
                    ("left", "L2", "amount", "", "missing amount"),
                    ("right", "R2", "amount", "", "missing amount"),
                    ("left", "L2", "currency", "", "missing currency"),
                    ("right", "R2", "currency", "", "missing currency"),
                    ("left", "L3", "amount", "1.000", "excess precision"),
                    ("right", "R3", "amount", "#N/A", "invalid amount text"),
                    ("left", "L4", "posted_on", "bad", "invalid date"),
                    ("left", "L5", "amount", "", "missing amount"),
                    ("right", "R6", "amount", "", "missing amount"),
                ], left=(-25, 2), right=(-28, 2))

    def test_one_sided_and_incomplete_quarantines_with_partial_coverage(self):
        for keys in (ID, COMPOSITE_KEY):
            with self.subTest(keys=keys):
                prefix = () if keys == ID else ("A|B",)
                headers = (*keys, "amount", "currency", "posted_on")
                missing = f"Quarantine, missing {keys[-1]}"
                left = ledger(headers, (*prefix, "", "-0.10", "USD", DAY),
                              (*prefix, "  ", "?", "USD", "bad"), (*prefix, "L-only", "", "USD", DAY),
                              (*prefix, "credit", "-0.25", "USD", DAY))
                right = ledger(headers, (*prefix, "", "1.230", "USD", DAY),
                               (*prefix, "  ", "-0.00", "USD", DAY), (*prefix, "R-only", "-0.50", "USD", "bad"),
                               (*prefix, "unknown", "0", "", DAY))
                self.publish(left, right, key_fields=keys, date_fields=("posted_on",))
                self.assert_export([
                    quarantine((*prefix, ""), "L1", missing, -10, posted_on=None),
                    quarantine((*prefix, "  "), "L2", missing, None, posted_on=None),
                    quarantine((*prefix, "L-only"), "L3", NO_RIGHT, None, posted_on=None),
                    quarantine((*prefix, "credit"), "L4", NO_RIGHT, -25, posted_on=None),
                    quarantine((*prefix, ""), "R1", missing, None, posted_on=None),
                    quarantine((*prefix, "  "), "R2", missing, 0, posted_on=None),
                    quarantine((*prefix, "R-only"), "R3", NO_LEFT, 50, posted_on=None),
                    quarantine((*prefix, "unknown"), "R4", NO_LEFT, None, posted_on=None),
                ], [
                    ("left", "L2", "amount", "?", "invalid amount text"),
                    ("left", "L2", "posted_on", "bad", "invalid date"),
                    ("left", "L3", "amount", "", "missing amount"),
                    ("right", "R1", "amount", "1.230", "excess precision"),
                    ("right", "R3", "posted_on", "bad", "invalid date"),
                    ("right", "R4", "currency", "", "missing currency"),
                ], left=(-35, 2), right=(-50, 2))

    def test_duplicate_composites_with_credit_zero_and_unpriced_rows(self):
        headers = (*COMPOSITE_KEY, "amount", "currency")
        key = ("A|B", "C")
        other = ("A", "B|C")
        left = ledger(headers, (*key, "-0.25", "USD"), (*key, "", "USD"), (*other, "0", "USD"))
        right = ledger(headers, (*other, "-0.01", "USD"), (*key, "0.00", "USD"), (*key, "1.234", "USD"))
        self.publish(left, right, key_fields=COMPOSITE_KEY)
        duplicate = "Quarantine, duplicate key on both sides (2 left, 2 right)"
        self.assert_export([
            quarantine(key, "L1", duplicate, -25), quarantine(key, "L2", duplicate, None),
            quarantine(key, "R2", duplicate, 0), quarantine(key, "R3", duplicate, None),
            pair(other, "L3", "R1", CHANGED, 1, "outside tolerance"),
        ], [("left", "L2", "amount", "", "missing amount"),
            ("right", "R3", "amount", "1.234", "excess precision")], left=(-25, 2), right=(-1, 2))

    def test_repeated_complete_scalar_ids_stop_at_reconciliation(self):
        repeated = ledger(MONEY, (" ID ", "", "USD"), (" ID ", "1", "USD"))
        for left, right, prefix in ((repeated, ledger(MONEY), "L"), (ledger(MONEY), repeated, "R")):
            with self.subTest(prefix=prefix):
                with self.assertRaisesRegex(ValueError, f"duplicate txn_id ' ID ' in {prefix}1 and {prefix}2"):
                    self.reconcile(left, right)
                self.assert_files(left, right)

    def test_optional_fields_literal_headers_collisions_and_replaced_files(self):
        lh = ("@side", "amount", "", "txn_id", "=column", "side", "currency", "#N/A", "memo")
        rh = ("currency", "source_ref", "txn_id", "amount", "@source_ref", "@@side", "#N/A", " note ")
        left = ledger(lh, ("0001", "000.10", "  ", "=A1", "=1+2", "left raw", "USD", "#REF!", "a, b\nç"))
        right = ledger(rh, ("USD", "#N/A", "=A1", "0.11", "R-007", "005", " ", "=2+2"))
        result = self.reconcile(left, right)
        self.replace_inputs(b"replacement", b"replacement")
        write_export(result, self.destination, profile="full")
        self.assert_export([pair("=A1", "L1", "R1", CHANGED, -1, "outside tolerance")],
                           left=(10, 1), right=(11, 1), metadata=("@@@side", "@@source_ref"))
        self.assert_files(b"replacement", b"replacement", published=True)

    def test_header_only_inputs_keep_order_optional_names_and_dates(self):
        lh = ("posted_on", "account", "", "currency", "ref", "amount")
        rh = ("ref", "currency", "amount", "posted_on", "account", "memo")
        empty_left, empty_right = ledger(lh), ledger(rh)
        result = self.reconcile(empty_left, empty_right, key_fields=COMPOSITE_KEY, date_fields=("posted_on",))
        self.replace_inputs(b"different left header", b"different right header")
        write_export(result, self.destination, profile="full")
        self.assert_export([], left=(0, 0), right=(0, 0))
        self.assert_files(b"different left header", b"different right header", published=True)
        data = ledger(rh, (" C ", "USD", "-0.00", DAY, " A ", "001"))
        self.publish(empty_left, data, key_fields=COMPOSITE_KEY, date_fields=("posted_on",))
        self.assert_export([quarantine((" A ", " C "), "R1", NO_LEFT, 0, posted_on=None)],
                           left=(0, 0), right=(0, 1))
        self.publish(data, empty_left, key_fields=COMPOSITE_KEY, date_fields=("posted_on",))
        self.assert_export([quarantine((" A ", " C "), "L1", NO_RIGHT, 0, posted_on=None)],
                           left=(0, 1), right=(0, 0))

    def test_keyword_only_profile_unknown_profile_and_missing_provenance(self):
        result = self.reconcile(ledger(MONEY), ledger(tuple(reversed(MONEY))))
        with self.assertRaises(TypeError):
            write_export(result, self.destination, "full")
        with self.assertRaises(ValueError):
            write_export(result, self.destination, profile="future")
        self.assert_files(*self.originals)
        for side in ("left", "right"):
            self.assert_rejected(replace(result, **{f"{side}_input_sha256": None}))
            self.assert_rejected(replace(result, **{f"{side}_headers": None}))
        self.assert_rejected(replace(result, date_fields=None))
        rows = read_ledger(self.left, "left")
        self.assertIsInstance(rows, list)
        self.assert_rejected(compare_rows(rows, []))
        # Even with both hashes, the old positional constructor has no source declarations.
        self.assert_rejected(Reconciliation((), 0, 0, (0, 0), (0, 0), 0, result.left_input_sha256,
                                            result.right_input_sha256, ID))

    def test_ooxml_rejection_and_clean_retry_from_held_result(self):
        good = ledger((*MONEY, "memo"), ("001", "0", "USD", "_X0041_"))
        result = self.reconcile(good, ledger(MONEY))
        bad = good.replace(b"_X0041_", b"memo_xaB9F_tail")
        self.left.write_bytes(bad)
        with self.assertRaisesRegex(ValueError, "Source rows.*OOXML escape.*_xaB9F_"):
            write_export(reconcile_csv(self.left, self.right), self.destination, profile="full")
        self.assert_files(bad, self.originals[1])
        write_export(result, self.destination, profile="full")
        self.assert_export([quarantine("001", "L1", NO_RIGHT, 0)], left=(0, 1), right=(0, 0))
        self.assert_files(bad, self.originals[1], published=True)

    def test_text_guards_cover_optional_cells_and_unused_headers(self):
        for bad in ("_x005F_", "a\x00b", "a\uffffb", "a\rb", "😀" * 16384):
            with self.subTest(prefix=bad[:12], location="header"):
                self.assert_rejected(self.reconcile(ledger(MONEY), ledger((*MONEY, bad))))
            with self.subTest(prefix=bad[:12], location="value"):
                self.assert_rejected(self.reconcile(ledger((*MONEY, "memo"), ("A", "0", "USD", bad)),
                                                    ledger(MONEY)))

    def test_excel_column_limit_includes_metadata_and_right_only_headers(self):
        left = ledger((*MONEY, *(f"l{i}" for i in range(8190))))
        right = ledger((*MONEY, *(f"r{i}" for i in range(8190))))
        self.assert_rejected(self.reconcile(left, right))  # 16,383 raw names plus two metadata cells.

    def test_excel_data_row_limits_for_diagnostics_dates_and_sources(self):
        with patch("reconciliation.export._MAX_DATA_ROWS", 12):
            rows = [(str(i), "?", "EUR", "bad") for i in range(3)]
            right = [(key, amount, "GBP", day) for key, amount, _, day in rows]
            self.assert_rejected(self.reconcile(ledger(DATED, *rows), ledger(DATED, *right),
                                                date_fields=("posted_on",)))
            for count in (4, 5):
                dates = tuple(f"d{i}" for i in range(count))
                rows = [(str(i), "0", "USD", *((DAY,) * count)) for i in range(3)]
                data = ledger((*MONEY, *dates), *rows)
                if count == 5:
                    self.assert_rejected(self.reconcile(data, data, date_fields=dates))
                else:
                    self.publish(data, data, date_fields=dates)
                    self.assert_export([
                        pair(str(i), f"L{i+1}", f"R{i+1}", EQUAL, 0, "equal", **dict.fromkeys(dates, True))
                        for i in range(3)
                    ], left=(0, 3), right=(0, 3))
            data = ledger(MONEY, *((str(i), "0", "USD") for i in range(7)))
            self.assert_rejected(self.reconcile(data, data))

    def test_excel_integer_limit_on_signed_cents_and_subtotals(self):
        max_amount = "9999999999999.99"
        data = ledger(MONEY, ("A", max_amount, "USD"))
        self.publish(data, ledger(MONEY), tolerance_cents=999_999_999_999_999)
        self.assert_export([quarantine("A", "L1", NO_RIGHT, 999_999_999_999_999)],
                           left=(999_999_999_999_999, 1), right=(0, 0))
        for left, right in (
            (data, ledger(MONEY, ("A", "-0.01", "USD"))),
            (ledger(MONEY, ("A", max_amount, "USD"), ("B", "0.01", "USD"), ("C", "", "USD")), data),
        ):
            self.assert_rejected(self.reconcile(left, right))
        self.assert_rejected(self.reconcile(data, data, tolerance_cents=1_000_000_000_000_000))

    def test_forged_counts_subtotals_source_references_and_signs(self):
        result = self.reconcile(ledger(MONEY, ("A", "0", "USD")),
                                ledger(MONEY, ("A", "0", "USD"), ("B", "-0.50", "USD")))
        paired, credit = result.outcomes
        for changes in ({"left_known_subtotal_cents": 1}, {"right_known_subtotal_cents": 50},
                        {"left_coverage": (0, 1)}, {"right_coverage": (2, 3)}, {"tolerance_cents": -1},
                        {"left_known_subtotal_cents": False}, {"outcomes": (None,)}):
            with self.subTest(changes=changes):
                self.assert_rejected(replace(result, **changes))
        for ref in ("L2", "R1", "R3", "R02", ""):
            with self.subTest(ref=ref):
                altered = replace(credit, right=replace(credit.right, ref=ref))
                self.assert_rejected(replace(result, outcomes=(paired, altered)))
        for changes in ({"contribution_cents": -50}, {"pair_difference_cents": 0},
                        {"amount_status": "equal"}, {"txn_id": "other"}, {"disposition": NO_RIGHT}):
            with self.subTest(changes=changes):
                self.assert_rejected(replace(result, outcomes=(paired, replace(credit, **changes))))

    def test_forged_pair_diagnostics_status_and_date_mappings(self):
        result = self.reconcile(ledger(DATED, ("A", "1.00", "USD", DAY), ("B", "1", "USD", DAY)),
                                ledger(DATED, ("A", "1.01", "USD", DAY), ("B", "1", "EUR", "bad")),
                                date_fields=("posted_on",), tolerance_cents=1)
        good, bad = result.outcomes
        for changes in ({"amount_status": "outside tolerance"}, {"pair_difference_cents": 1},
                        {"contribution_cents": False}, {"date_comparisons": {"posted_on": 1}},
                        {"date_comparisons": {}}, {"date_comparisons": {"posted_on": False}},
                        {"left": replace(good.left, dates={"posted_on": None})}):
            with self.subTest(changes=changes):
                self.assert_rejected(replace(result, outcomes=(replace(good, **changes), bad)))
        issue = next(d for d in bad.diagnostics if d.reason == "invalid date")
        for change in ({"side": "left"}, {"ref": "R1"}, {"raw": DAY}, {"field": "amount"},
                       {"reason": "invalid amount text"}):
            altered = replace(issue, **change)

            def alter(issues):
                return tuple(altered if d == issue else d for d in issues)

            row = replace(bad.right, diagnostics=alter(bad.right.diagnostics))
            forged = replace(bad, right=row, diagnostics=alter(bad.diagnostics))
            with self.subTest(change=change):
                self.assert_rejected(replace(result, outcomes=(good, forged)))
        for changes in ({"diagnostics": bad.diagnostics[:-1]}, {"diagnostics": (*bad.diagnostics, issue)},
                        {"right": replace(bad.right, diagnostics=())}, {"contribution_cents": 0},
                        {"pair_difference_cents": 0}, {"amount_status": "equal"},
                        {"date_comparisons": {"posted_on": False}},
                        {"right": replace(bad.right, amount_cents=100)}):
            with self.subTest(changes=changes):
                self.assert_rejected(replace(result, outcomes=(good, replace(bad, **changes))))

    def test_interrupted_manifest_retry_and_occupied_destination(self):
        left = ledger(MONEY, ("A", "", "USD"))
        right = ledger(MONEY, ("A", "-0.25", "USD"))
        result = self.reconcile(left, right)

        def interrupt(manifest, stream, **kwargs):
            self.assertEqual(manifest["schema_version"], 4)
            self.assertEqual(list(self.destination.iterdir()), [])
            stream.write("{")
            raise OSError("interrupted manifest")

        with patch("json.dump", side_effect=interrupt), self.assertRaisesRegex(OSError, "interrupted"):
            write_export(result, self.destination, profile="full")
        self.assert_files(left, right)
        write_export(result, self.destination, profile="full")
        self.assert_export([pair("A", "L1", "R1", "Linked exception, missing left amount", None, None)],
                           [("left", "L1", "amount", "", "missing amount")], left=(0, 0), right=(-25, 1))
        saved = {p: p.read_bytes() for p in self.destination.iterdir()}
        with self.assertRaises(FileExistsError):
            write_export(result, self.destination, profile="full")
        self.assertEqual({p: p.read_bytes() for p in self.destination.iterdir()}, saved)
        self.assert_files(left, right, published=True)

    def test_result_only_export_requires_consistent_known_declarations(self):
        left = ledger(DATED, ("A", "0", "USD", DAY))
        rh = ("posted_on", "currency", "amount", "txn_id", "")
        right = ledger(rh)
        result = self.reconcile(left, right, date_fields=("posted_on",))
        for changes in ({"left_headers": (*DATED, "extra")}, {"right_headers": (*rh, "")},
                        {"right_headers": MONEY}, {"date_fields": ()}, {"date_fields": ("unknown",)}):
            with self.subTest(changes=changes):
                self.assert_rejected(replace(result, **changes))
        rows = read_ledger(self.left, "left", ID, ("posted_on",))
        direct = replace(compare_rows(rows, []), left_input_sha256=sha256(left).hexdigest(),
                         right_input_sha256=sha256(right).hexdigest(), left_headers=DATED,
                         right_headers=rh, date_fields=("posted_on",))
        write_export(direct, self.destination, profile="full")
        self.assert_export([quarantine("A", "L1", NO_RIGHT, 0, posted_on=None)],
                           left=(0, 1), right=(0, 0))

    def test_forged_links_and_duplicate_counts(self):
        headers = (*COMPOSITE_KEY, "amount", "currency")
        row = ("A", "B", "0", "USD")
        result = self.reconcile(ledger(headers, row, row), ledger(headers, row), key_fields=COMPOSITE_KEY)
        first, second, right = sorted(result.outcomes, key=lambda o: (o.left or o.right).ref)
        false_pair = replace(first, right=right.right, disposition=EQUAL, pair_difference_cents=0,
                             contribution_cents=0, amount_status="equal")
        self.assert_rejected(replace(result, outcomes=(false_pair, second)))
        wrong = "Quarantine, duplicate key on right (1 left, 2 right)"
        self.assert_rejected(replace(result, outcomes=tuple(replace(o, disposition=wrong)
                                                           for o in result.outcomes)))

    def test_round_trip_assertions_detect_independent_artifact_corruption(self):
        self.publish(ledger((*DATED, "memo"), ("A", "1", "USD", "2026-04-31", "0004")),
                     ledger(DATED, ("A", "1.01", "USD", DAY)), date_fields=("posted_on",), tolerance_cents=1)

        def verify():
            self.assert_export([
                pair("A", "L1", "R1", LINKED, -1, "within tolerance", posted_on=None)
            ], [("left", "L1", "posted_on", "2026-04-31", "invalid date")], left=(100, 1), right=(101, 1))

        verify()
        xlsx, audit = self.destination / WORKBOOK, self.destination / MANIFEST

        def update_workbook_digest():
            manifest = json.loads(audit.read_bytes())
            manifest["workbook"]["sha256"] = sha256(xlsx.read_bytes()).hexdigest()
            audit.write_text(json.dumps(manifest), encoding="utf-8")

        with closing(load_workbook(xlsx)) as book:
            book.save(xlsx)
        update_workbook_digest()
        verify()
        original_xlsx, original_json = xlsx.read_bytes(), audit.read_bytes()
        for sheet, selector, match, column, changed in (
            ("Source rows", "side", "left", "posted_on", DAY),
            ("Source rows", "side", "left", "memo", "4"),
            ("Outcomes", "txn_id", "A", "amount_status", "outside tolerance"),
            ("Diagnostics", "side", "left", "source_ref", "R1"),
            ("Summary", "metric", "right_usable_row_count", "value", 0),
        ):
            with self.subTest(sheet=sheet, column=column):
                with closing(load_workbook(xlsx)) as book:
                    header, *rows = book[sheet].rows
                    names = [cell.value for cell in header]
                    row, = (row for row in rows if row[names.index(selector)].value == match)
                    row[names.index(column)].value = changed
                    book.save(xlsx)
                # Updating the digest isolates worksheet content from byte-level detection.
                update_workbook_digest()
                with self.assertRaises(AssertionError):
                    verify()
                xlsx.write_bytes(original_xlsx)
                audit.write_bytes(original_json)

        for path, changed in (
            (("diagnostics", 0, "raw_value"), DAY), (("diagnostics", 0, "side"), "right"),
            (("outcomes", 0, "amount_status"), "outside tolerance"),
            (("summary", "left_usable_row_count"), 0), (("source_headers", "left", 4), "other"),
            (("inputs", "left", "sha256"), "0" * 64), (("inputs", "right", "sha256"), "0" * 64),
            (("workbook", "sha256"), "0" * 64),
        ):
            with self.subTest(path=path):
                manifest = json.loads(original_json)
                parent = manifest
                for key in path[:-1]:
                    parent = parent[key]
                parent[path[-1]] = changed
                audit.write_text(json.dumps(manifest), encoding="utf-8")
                with self.assertRaises(AssertionError):
                    verify()
        audit.write_bytes(original_json)
        verify()
