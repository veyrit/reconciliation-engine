import hashlib
import json
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from openpyxl import load_workbook

from reconciliation import reconcile_csv
from reconciliation.core import ACCOUNT_REF_FIELDS
from reconciliation.export import write_export
from tests.test_example3 import EQUAL, LEFT, MISSING_LEFT, MISSING_RIGHT, RIGHT
from tests.test_export import HEADER, MANIFEST, WORKBOOK, legacy_export_fixture


DIAGNOSTIC_HEADER = ("side", "source_ref", "field", "raw_value", "reason")


class MissingAmountExportTests(unittest.TestCase):
    def setUp(self):
        self.parent = Path(self.enterContext(TemporaryDirectory()))
        self.left = self.parent / "first.csv"
        self.right = self.parent / "second.csv"
        self.destination = self.parent / "export"

    def reconcile(self, left, right, **settings):
        self.left.write_bytes(left)
        self.right.write_bytes(right)
        return reconcile_csv(self.left, self.right, **settings)

    def assert_export(
        self, left, right, outcomes, sources, *, totals, partial=None, missing=(), tolerance=0,
    ):
        left_total, right_total, net = totals
        summary = {
            "currency": "USD", "tolerance_cents": tolerance,
            "left_total_cents": left_total, "right_total_cents": right_total,
            "ledger_difference_cents": net,
            "left_row_count": sum(row[0] == "left" for row in sources),
            "right_row_count": sum(row[0] == "right" for row in sources),
            "outcome_count": len(outcomes),
        }
        sheets = {
            "Summary": (("metric", "value"), summary.items()),
            "Outcomes": (("txn_id", "disposition", "left_ref", "right_ref",
                          "pair_difference_cents", "contribution_cents"), outcomes),
            "Source rows": (("side", "ref", "txn_id", "amount", "currency"), sources),
        }
        schema = {"schema_version": 1}
        if partial is not None:
            left_known, right_known, left_usable, right_usable = partial
            summary.update(
                left_known_subtotal_cents=left_known, right_known_subtotal_cents=right_known,
                left_usable_row_count=left_usable, right_usable_row_count=right_usable,
            )
            sheets["Diagnostics"] = (DIAGNOSTIC_HEADER, [
                (side, ref, "amount", None, "missing amount") for side, ref in missing
            ])
            schema = {"schema_version": 3, "key_fields": ["txn_id"]}

        self.assertCountEqual([p.name for p in self.destination.iterdir()], [WORKBOOK, MANIFEST])
        path = self.destination / WORKBOOK
        with closing(load_workbook(path, data_only=False)) as book:
            self.assertEqual(book.sheetnames, list(sheets))
            for name, (header, rows) in sheets.items():
                sheet = book[name]
                actual_header, *actual_rows = sheet.values
                self.assertEqual(actual_header, header, name)
                if name == "Summary":
                    self.assertEqual(actual_rows, list(rows), name)
                else:
                    self.assertCountEqual(actual_rows, rows, name)
                for row in sheet.iter_rows():
                    for cell in row:
                        if isinstance(cell.value, str):
                            self.assertEqual(cell.data_type, "s", cell.coordinate)
                        else:
                            self.assertEqual(cell.data_type, "n", cell.coordinate)
                            if cell.value is not None:
                                self.assertIs(type(cell.value), int, cell.coordinate)

        manifest = json.loads((self.destination / MANIFEST).read_text(encoding="utf-8"))
        if partial is not None:
            diagnostics = manifest.pop("diagnostics")
            self.assertIsInstance(diagnostics, list)
            self.assertCountEqual(diagnostics, [
                {"side": side, "source_ref": ref, "field": "amount", "raw_value": "",
                 "reason": "missing amount"} for side, ref in missing
            ])
        self.assertEqual(manifest, {
            **schema,
            "inputs": {
                "left": {"sha256": hashlib.sha256(left).hexdigest()},
                "right": {"sha256": hashlib.sha256(right).hexdigest()},
            },
            "workbook": {
                "filename": WORKBOOK, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            },
            "summary": summary,
        })
        self.assertIs(type(manifest["schema_version"]), int)
        for metric, expected in summary.items():
            self.assertIs(type(manifest["summary"][metric]), type(expected), metric)

    def check_worked(self, left, right, first_outcome, first_amounts, **expected):
        result = self.reconcile(left, right)
        self.assertEqual(result.left_coverage, (2 if first_outcome == MISSING_LEFT else 3, 3))
        self.assertEqual(result.right_coverage, (2 if first_outcome == MISSING_RIGHT else 3, 3))
        write_export(result, self.destination)
        self.assert_export(left, right, [
            ("TX-301", first_outcome, "L1", "R1", *first_amounts),
            ("TX-302", EQUAL, "L2", "R2", 0, 0),
            ("TX-303", EQUAL, "L3", "R3", 0, 0),
        ], [
            ("left", "L1", "TX-301", None if first_outcome == MISSING_LEFT else "0.00", "USD"),
            ("right", "R1", "TX-301", None if first_outcome == MISSING_RIGHT else "0.00", "USD"),
            ("left", "L2", "TX-302", "0.00", "USD"), ("right", "R2", "TX-302", "0.00", "USD"),
            ("left", "L3", "TX-303", "12.50", "USD"), ("right", "R3", "TX-303", "12.50", "USD"),
        ], **expected)
        self.assertEqual((self.left.read_bytes(), self.right.read_bytes()), (left, right))

    def test_worked_missing_left(self):
        self.check_worked(LEFT.read_bytes(), RIGHT.read_bytes(), MISSING_LEFT, (None, None),
                          totals=(None, 1250, None), partial=(1250, 1250, 2, 3),
                          missing=[("left", "L1")])

    def test_swapped_missing_right(self):
        self.check_worked(RIGHT.read_bytes(), LEFT.read_bytes(), MISSING_RIGHT, (None, None),
                          totals=(1250, None, None), partial=(1250, 1250, 3, 2),
                          missing=[("right", "R1")])

    def test_explicit_zero_control_uses_v1(self):
        left = LEFT.read_bytes().replace(b"TX-301,,USD", b"TX-301,0.00,USD", 1)
        self.check_worked(left, RIGHT.read_bytes(), EQUAL, (0, 0), totals=(1250, 1250, 0))

    def test_reordered_nonzero_counterpart_after_path_replacement(self):
        left = ('amount,currency,txn_id\r\n-0.00,USD, padded \r\n0012.50,USD,#N/A\r\n'
                '"",USD,=clé+1\r\n').encode()
        right = ("txn_id,currency,amount\n#N/A,USD,12.51\n=clé+1,USD,-03.75\n"
                 " padded ,USD,000.0").encode()
        result = self.reconcile(left, right, tolerance_cents=1)
        for path in (self.left, self.right):
            replacement = path.with_suffix(".next")
            replacement.write_bytes(b"replacement")
            replacement.replace(path)
        write_export(result, self.destination)
        self.assert_export(left, right, [
            ("=clé+1", MISSING_LEFT, "L3", "R2", None, None),
            ("#N/A", "Paired, changed amount", "L2", "R1", -1, -1),
            (" padded ", EQUAL, "L1", "R3", 0, 0),
        ], [
            ("left", "L1", " padded ", "-0.00", "USD"), ("right", "R3", " padded ", "000.0", "USD"),
            ("left", "L2", "#N/A", "0012.50", "USD"), ("right", "R1", "#N/A", "12.51", "USD"),
            ("left", "L3", "=clé+1", None, "USD"), ("right", "R2", "=clé+1", "-03.75", "USD"),
        ], totals=(None, 876, None), partial=(1250, 876, 2, 3), missing=[("left", "L3")],
            tolerance=1)
        self.assertEqual((self.left.read_bytes(), self.right.read_bytes()), (b"replacement",) * 2)

    def test_zero_complete_total_and_multiple_missing_fields(self):
        left = HEADER + b"A,000,USD\nB,-0.00,USD\n"
        right = HEADER + b"B,,USD\nA,,USD\n"
        write_export(self.reconcile(left, right), self.destination)
        self.assert_export(left, right, [
            ("A", MISSING_RIGHT, "L1", "R2", None, None),
            ("B", MISSING_RIGHT, "L2", "R1", None, None),
        ], [
            ("left", "L1", "A", "000", "USD"), ("right", "R2", "A", None, "USD"),
            ("left", "L2", "B", "-0.00", "USD"), ("right", "R1", "B", None, "USD"),
        ], totals=(0, None, None), partial=(0, 0, 2, 0), missing=[("right", "R2"), ("right", "R1")])

    def test_both_ledgers_partial_with_priced_one_sided_rows(self):
        left = HEADER + b"A,,USD\nB,2.00,USD\nC,-0.50,USD\n"
        right = HEADER + b"B,,USD\nA,0,USD\nD,0.75,USD\n"
        write_export(self.reconcile(left, right), self.destination)
        self.assert_export(left, right, [
            ("A", MISSING_LEFT, "L1", "R2", None, None),
            ("B", MISSING_RIGHT, "L2", "R1", None, None),
            ("C", "Quarantine, missing right counterpart", "L3", None, None, -50),
            ("D", "Quarantine, missing left counterpart", None, "R3", None, -75),
        ], [
            ("left", "L1", "A", None, "USD"), ("right", "R2", "A", "0", "USD"),
            ("left", "L2", "B", "2.00", "USD"), ("right", "R1", "B", None, "USD"),
            ("left", "L3", "C", "-0.50", "USD"), ("right", "R3", "D", "0.75", "USD"),
        ], totals=(None, None, None), partial=(150, 75, 2, 2),
            missing=[("left", "L1"), ("right", "R1")])

    def assert_rejected(self, result):
        with TemporaryDirectory(dir=self.parent) as directory:
            parent = Path(directory)
            with self.assertRaises(ValueError):
                write_export(result, parent / "export")
            self.assertEqual(list(parent.iterdir()), [])

    def test_other_unpriced_rows_cannot_accompany_supported_exception(self):
        for left_row, right_row in (
            (b"B,,USD", b"B,,USD"), (b"B,,USD", b""), (b"", b"B,,USD"),
            (b"B, ,USD", b"B,0,USD"), (b"B,,USD", b"B,1.000,USD"),
            (b"B,,EUR", b"B,0,USD"), (b"B,,USD", b"B,0,EUR"), (b"B,,", b"B,0,"),
            (b",,USD", b",0,USD"),
        ):
            with self.subTest(left_row=left_row, right_row=right_row):
                self.assert_rejected(self.reconcile(
                    HEADER + b"A,,USD\n" + left_row, HEADER + b"A,0,USD\n" + right_row,
                ))

    def test_date_extra_source_fields_and_partial_composite(self):
        left = HEADER + b"2026-12-04,,USD\n"
        right = HEADER + b"2026-12-04,0,USD\n"
        extra = b"txn_id,amount,currency,memo\n2026-12-04,,USD,keep me\n"
        composite = b"account,ref,amount,currency\n"
        for a, b, settings in (
            (left, right, {"date_fields": ("txn_id",)}),
            (extra, right, {}), (left, extra.replace(b",,USD", b",0,USD"), {}),
            (composite + b"A,B,,USD\n", composite + b"A,B,0,USD\n",
             {"key_fields": ACCOUNT_REF_FIELDS}),
        ):
            with self.subTest(left=a, right=b, settings=settings):
                self.assert_rejected(legacy_export_fixture(self.reconcile, a, b, **settings))

    def test_missing_diagnostic_must_identify_actual_field_on_both_records(self):
        result = self.reconcile(HEADER + b"A,,USD\n", HEADER + b"A,0,USD\n")
        pair, = result.outcomes
        issue, = pair.diagnostics
        for changes in (
            {"side": "right"}, {"ref": "L2"}, {"field": "currency"},
            {"raw": "0.00"}, {"reason": "invalid amount text"},
        ):
            with self.subTest(changes=changes):
                issues = (replace(issue, **changes),)
                altered = replace(pair, diagnostics=issues,
                                  left=replace(pair.left, diagnostics=issues))
                self.assert_rejected(replace(result, outcomes=(altered,)))
        for outcome in (
            replace(pair, diagnostics=()), replace(pair, left=replace(pair.left, diagnostics=())),
            replace(pair, right=replace(pair.right, diagnostics=(issue,))),
            replace(pair, diagnostics=(issue, issue),
                    left=replace(pair.left, diagnostics=(issue, issue))),
        ):
            with self.subTest(outcome=outcome):
                self.assert_rejected(replace(result, outcomes=(outcome,)))

    def test_missing_outcome_and_sources_must_agree(self):
        result = self.reconcile(HEADER + b"A,0,USD\n", HEADER + b"A,,USD\n")
        pair, = result.outcomes
        for outcome in (
            replace(pair, txn_id="B"), replace(pair, left=None),
            replace(pair, disposition=MISSING_LEFT),
            replace(pair, pair_difference_cents=0), replace(pair, contribution_cents=0),
            replace(pair, amount_status="equal"), replace(pair, date_comparisons={"day": None}),
            replace(pair, left=replace(pair.left, dates={"day": None})),
            replace(pair, left=replace(pair.left, amount_cents=None)),
            replace(pair, right=replace(pair.right, amount_cents=0)),
            replace(pair, right=replace(pair.right,
                                        fields={**pair.right.fields, "amount": "-0.00"})),
            replace(pair, left=replace(pair.left, fields={**pair.left.fields, "amount": ""})),
        ):
            with self.subTest(outcome=outcome):
                self.assert_rejected(replace(result, outcomes=(outcome,)))
        for raw in (" ", "0.000"):
            with self.subTest(counterpart_raw=raw):
                counterpart = replace(pair.left, fields={**pair.left.fields, "amount": raw})
                self.assert_rejected(replace(result, outcomes=(replace(pair, left=counterpart),)))

    def test_partial_profile_requires_consistent_rows_and_coverage(self):
        result = self.reconcile(HEADER + b"A,,USD\nB,0,USD\n", HEADER + b"A,0,USD\nB,0,USD\n")
        missing, priced = result.outcomes
        repeated_ref = replace(priced, left=replace(priced.left, ref="L1"))
        bad_raw = replace(priced.right, fields={**priced.right.fields, "amount": "$0"})
        for inconsistent in (
            replace(result, left_coverage=(2, 2)), replace(result, right_coverage=(1, 2)),
            replace(result, left_coverage=(2, 3)), replace(result, outcomes=(priced,)),
            replace(result, outcomes=(missing, missing), left_coverage=(0, 2)),
            replace(result, outcomes=(missing, repeated_ref)),
            replace(result, outcomes=(missing, replace(priced, right=bad_raw))),
        ):
            with self.subTest(result=inconsistent):
                self.assert_rejected(inconsistent)

    def test_partial_export_requires_input_hashes_and_representable_cells(self):
        result = self.reconcile(HEADER + b"A,,USD\n", HEADER + b"A,0,USD\n")
        self.assert_rejected(replace(result, left_input_sha256=None))
        self.assert_rejected(replace(result, right_input_sha256="F" * 64))
        with patch("reconciliation.export._MAX_DATA_ROWS", 1):
            self.assert_rejected(result)
        key = b"x" * 32768
        self.assert_rejected(self.reconcile(HEADER + key + b",,USD\n", HEADER + key + b",0,USD\n"))
        for amount in (b"10000000000000.00", b"-10000000000000.00"):
            with self.subTest(amount=amount):
                self.assert_rejected(self.reconcile(
                    HEADER + b"A,,USD\nB," + amount + b",USD\n", HEADER + b"A,0,USD\nB,,USD\n",
                ))

    def test_partial_write_rollback_retry_and_occupied_destination(self):
        result = self.reconcile(LEFT.read_bytes(), RIGHT.read_bytes())
        (self.parent / MANIFEST).write_bytes(b"existing manifest")
        before = {p: p.read_bytes() for p in self.parent.iterdir()}

        def fail(manifest, stream, **kwargs):
            self.assertEqual(manifest["schema_version"], 3)
            self.assertEqual(list(self.destination.iterdir()), [])
            stream.write("{")
            raise OSError("interrupted manifest")

        with patch("json.dump", side_effect=fail), self.assertRaisesRegex(OSError, "interrupted"):
            write_export(result, self.destination)
        self.assertEqual({p: p.read_bytes() for p in self.parent.iterdir()}, before)
        write_export(result, self.destination)
        published = {p.name: p.read_bytes() for p in self.destination.iterdir()}
        self.assertEqual(set(published), {WORKBOOK, MANIFEST})
        with self.assertRaises(FileExistsError):
            write_export(result, self.destination)
        self.assertEqual({p.name: p.read_bytes() for p in self.destination.iterdir()}, published)
