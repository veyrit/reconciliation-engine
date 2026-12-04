import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from reconciliation import reconcile_csv
from reconciliation.core import Diagnostic
from reconciliation.export import write_export
from tests import test_export_composite as v2
from tests.test_example4 import LEFT, MISSING_REF, RIGHT


MISSING_ACCOUNT = "Quarantine, missing account"
MISSING_BOTH = "Quarantine, missing account and ref"
EQUAL = "Paired, equal amounts"


class IncompleteKeyExportTests(unittest.TestCase):
    # Use the same temporary ledgers and schema v2 round-trip assertions as Example 2.
    setUp = v2.CompositeExportTests.setUp
    reconcile = v2.CompositeExportTests.reconcile
    assert_export = v2.CompositeExportTests.assert_export

    def assert_rejected(self, result):
        with TemporaryDirectory(dir=self.parent) as directory:
            parent = Path(directory)
            with self.assertRaises(ValueError):
                write_export(result, parent / "export")
            self.assertEqual(list(parent.iterdir()), [])

    def check_worked(self, left, right, totals, *, left_missing, right_missing, pair):
        result = self.reconcile(left, right)
        self.assertEqual((result.left_coverage, result.right_coverage), ((2, 2), (2, 2)))
        write_export(result, self.destination)
        left_ref, left_raw, left_contribution = left_missing
        right_ref, right_raw, right_contribution = right_missing
        pair_left, pair_right = pair
        self.assert_export(left, right, totals, [
            ("OPER", None, MISSING_REF, left_ref, None, None, left_contribution),
            ("OPER", "R-11", EQUAL, pair_left, pair_right, 0, 0),
            ("OPER", None, MISSING_REF, None, right_ref, None, right_contribution),
        ], [
            ("left", left_ref, "OPER", None, left_raw, "USD"),
            ("left", pair_left, "OPER", "R-11", "10.00", "USD"),
            ("right", pair_right, "OPER", "R-11", "10.00", "USD"),
            ("right", right_ref, "OPER", None, right_raw, "USD"),
        ])
        self.assertEqual((self.left.read_bytes(), self.right.read_bytes()), (left, right))

    def test_worked_example(self):
        self.check_worked(LEFT.read_bytes(), RIGHT.read_bytes(), (1750, 1750, 0),
                          left_missing=("L1", "7.50", 750), right_missing=("R2", "7.50", -750),
                          pair=("L2", "R1"))

    def test_unequal_incomplete_amounts(self):
        right = RIGHT.read_bytes().replace(b"7.50", b"7.25")
        self.check_worked(LEFT.read_bytes(), right, (1750, 1725, 25),
                          left_missing=("L1", "7.50", 750), right_missing=("R2", "7.25", -725),
                          pair=("L2", "R1"))

    def test_swapped_unequal_amounts(self):
        left = RIGHT.read_bytes().replace(b"7.50", b"7.25")
        self.check_worked(left, LEFT.read_bytes(), (1725, 1750, -25),
                          left_missing=("L2", "7.25", 725), right_missing=("R1", "7.50", -750),
                          pair=("L1", "R2"))

    def test_repeated_incomplete_rows_alongside_complete_duplicate_group(self):
        repeated = b"TILL,,007.5,USD\n" * 2
        left = v2.HEADER + repeated + b"A,B,3,USD\nA,B,4,USD\n"
        right = v2.HEADER + repeated + b"A,B,-0.25,USD\n"
        write_export(self.reconcile(left, right), self.destination)
        duplicate = "Quarantine, duplicate key on left (2 left, 1 right)"
        self.assert_export(left, right, (2200, 1475, 725), [
            ("TILL", None, MISSING_REF, "L1", None, None, 750),
            ("TILL", None, MISSING_REF, "L2", None, None, 750),
            ("TILL", None, MISSING_REF, None, "R1", None, -750),
            ("TILL", None, MISSING_REF, None, "R2", None, -750),
            ("A", "B", duplicate, "L3", None, None, 300),
            ("A", "B", duplicate, "L4", None, None, 400),
            ("A", "B", duplicate, None, "R3", None, 25),
        ], [
            ("left", "L1", "TILL", None, "007.5", "USD"),
            ("left", "L2", "TILL", None, "007.5", "USD"),
            ("right", "R1", "TILL", None, "007.5", "USD"),
            ("right", "R2", "TILL", None, "007.5", "USD"),
            ("left", "L3", "A", "B", "3", "USD"),
            ("left", "L4", "A", "B", "4", "USD"),
            ("right", "R3", "A", "B", "-0.25", "USD"),
        ])

    def test_empty_and_all_space_components_in_each_column(self):
        left = v2.HEADER + b",B,1,USD\nA,,1,USD\n   ,B,1,USD\nA,   ,1,USD\n"
        right = v2.HEADER + b",,-0.00,USD\n  ,,0,USD\n,   ,-0.25,USD\n"
        write_export(self.reconcile(left, right), self.destination)
        self.assert_export(left, right, (400, -25, 425), [
            (None, "B", MISSING_ACCOUNT, "L1", None, None, 100),
            ("A", None, MISSING_REF, "L2", None, None, 100),
            ("   ", "B", MISSING_ACCOUNT, "L3", None, None, 100),
            ("A", "   ", MISSING_REF, "L4", None, None, 100),
            (None, None, MISSING_BOTH, None, "R1", None, 0),
            ("  ", None, MISSING_BOTH, None, "R2", None, 0),
            (None, "   ", MISSING_BOTH, None, "R3", None, 25),
        ], [
            ("left", "L1", None, "B", "1", "USD"),
            ("left", "L2", "A", None, "1", "USD"),
            ("left", "L3", "   ", "B", "1", "USD"),
            ("left", "L4", "A", "   ", "1", "USD"),
            ("right", "R1", None, None, "-0.00", "USD"),
            ("right", "R2", "  ", None, "0", "USD"),
            ("right", "R3", None, "   ", "-0.25", "USD"),
        ])

    def test_literal_fields_and_original_hashes_after_path_replacement(self):
        left = ("amount,ref,currency,account\r\n0007.2,,USD,=1+1\r\n"
                "-0.00,#N/A,USD,   \r\n1.20,\u00a0,USD,\t\r\n").encode()
        right = ("ref,account,amount,currency\n\u00a0,\t,1.22,USD\n,=1+1,-00.25,USD").encode()
        result = self.reconcile(left, right, tolerance_cents=2)
        for path in (self.left, self.right):
            replacement = path.with_suffix(".next")
            replacement.write_bytes(b"replacement")
            replacement.replace(path)
        write_export(result, self.destination)
        self.assert_export(left, right, (840, 97, 743), [
            ("=1+1", None, MISSING_REF, "L1", None, None, 720),
            ("   ", "#N/A", MISSING_ACCOUNT, "L2", None, None, 0),
            ("\t", "\u00a0", "Paired, changed amount", "L3", "R1", -2, -2),
            ("=1+1", None, MISSING_REF, None, "R2", None, 25),
        ], [
            ("left", "L1", "=1+1", None, "0007.2", "USD"),
            ("left", "L2", "   ", "#N/A", "-0.00", "USD"),
            ("left", "L3", "\t", "\u00a0", "1.20", "USD"),
            ("right", "R1", "\t", "\u00a0", "1.22", "USD"),
            ("right", "R2", "=1+1", None, "-00.25", "USD"),
        ], tolerance=2)
        self.assertEqual((self.left.read_bytes(), self.right.read_bytes()), (b"replacement",) * 2)

    def test_incomplete_keys_cannot_form_a_pair(self):
        data = v2.HEADER + b"A,,1,USD\n"
        result = self.reconcile(data, data)
        left = next(item for item in result.outcomes if item.left is not None)
        right = next(item.right for item in result.outcomes if item.right is not None)
        false_pair = replace(left, right=right, pair_difference_cents=0)
        for outcome in (false_pair, replace(false_pair, disposition=EQUAL, amount_status="equal",
                                            contribution_cents=0)):
            with self.subTest(disposition=outcome.disposition):
                self.assert_rejected(replace(result, outcomes=(outcome,)))

    def test_inconsistent_quarantine(self):
        data = v2.HEADER + b"  ,,0.01,USD\n"
        for side, left, right in (("left", data, v2.HEADER), ("right", v2.HEADER, data)):
            result = self.reconcile(left, right)
            outcome, = result.outcomes
            row = getattr(outcome, side)
            for changes in (
                {"txn_id": ("", "  ")}, {"txn_id": ("  ", None)}, {side: None},
                {"disposition": MISSING_ACCOUNT}, {"disposition": MISSING_REF},
                {"disposition": "Quarantine, missing ref and account"},
                {"disposition": "Quarantine, missing right counterpart"},
                {"pair_difference_cents": 0}, {"amount_status": "equal"},
                {"contribution_cents": -outcome.contribution_cents},
                {"contribution_cents": 0}, {"contribution_cents": True},
                {"contribution_cents": None}, {"date_comparisons": {"ref": None}},
                {"diagnostics": (Diagnostic(side, row.ref, "ref", "", "missing ref"),)},
            ):
                with self.subTest(side=side, changes=changes):
                    self.assert_rejected(replace(result, outcomes=(replace(outcome, **changes),)))

    def test_missing_field_reason_requires_an_actual_missing_component(self):
        result = self.reconcile(v2.HEADER + b"A,\t,1,USD\n", v2.HEADER)
        outcome, = result.outcomes
        for reason in (MISSING_REF, MISSING_ACCOUNT, MISSING_BOTH):
            with self.subTest(reason=reason):
                self.assert_rejected(replace(result, outcomes=(replace(outcome, disposition=reason),)))

    def test_inconsistent_priced_source_or_coverage(self):
        result = self.reconcile(v2.HEADER, v2.HEADER + b"A,,1,USD\n")
        outcome, = result.outcomes
        row = outcome.right
        for changes in (
            {"fields": {**row.fields, "ref": " "}}, {"fields": {**row.fields, "memo": "extra"}},
            {"fields": {**row.fields, "currency": "EUR"}}, {"amount_cents": None},
            {"fields": {**row.fields, "amount": ""}}, {"fields": {**row.fields, "amount": "x"}},
            {"fields": {**row.fields, "amount": "1.000"}}, {"fields": {**row.fields, "amount": "2"}},
            {"dates": {"ref": None}}, {"ref": ""},
            {"diagnostics": (Diagnostic("right", "R1", "ref", "", "missing ref"),)},
        ):
            with self.subTest(changes=changes):
                changed = replace(outcome, right=replace(row, **changes))
                self.assert_rejected(replace(result, outcomes=(changed,)))
        self.assert_rejected(replace(result, right_coverage=(0, 1)))
        self.assert_rejected(replace(result, right_coverage=(2, 2)))
        self.assert_rejected(replace(result, outcomes=(outcome, outcome), right_coverage=(2, 2),
                                     right_known_subtotal_cents=200))

    def test_unpriced_composites_and_incomplete_scalar_ids(self):
        left = v2.HEADER + b"A,,1,USD\nX,Y,2,USD\n"
        for record in (b"A,,,USD\n", b"A,,0.000,USD\n", b"A,,1,EUR\n", b"X,Y,,USD\n"):
            with self.subTest(record=record):
                self.assert_rejected(self.reconcile(left, v2.HEADER + record))
        for identifier in (b"", b"   "):
            with self.subTest(identifier=identifier):
                header = b"txn_id,amount,currency\n"
                self.left.write_bytes(header + identifier + b",1,USD\n")
                self.right.write_bytes(header)
                self.assert_rejected(reconcile_csv(self.left, self.right))

    def test_input_digests_and_workbook_limits(self):
        result = self.reconcile(LEFT.read_bytes(), RIGHT.read_bytes())
        self.assert_rejected(replace(result, left_input_sha256=None))
        self.assert_rejected(replace(result, right_input_sha256="A" * 64))
        with patch("reconciliation.export._MAX_DATA_ROWS", 3):
            self.assert_rejected(result)
        for record in (b"A," + b" " * 32768 + b",1,USD\n", b",A\x00,1,USD\n",
                       b"A,,10000000000000.00,USD\n"):
            with self.subTest(record=record[:30]):
                self.assert_rejected(self.reconcile(v2.HEADER + record, v2.HEADER))

    def test_interrupted_publication_releases_destination_for_retry(self):
        result = self.reconcile(LEFT.read_bytes(), RIGHT.read_bytes())
        (self.parent / v2.WORKBOOK).write_bytes(b"existing workbook")
        before = {p: p.read_bytes() for p in self.parent.iterdir()}

        def interrupt(manifest, stream, **kwargs):
            self.assertEqual(manifest["schema_version"], 2)
            self.assertEqual(list(self.destination.iterdir()), [])
            stream.write("{")
            raise OSError("interrupted manifest")

        with patch("json.dump", side_effect=interrupt), self.assertRaisesRegex(OSError, "interrupted"):
            write_export(result, self.destination)
        self.assertEqual({p: p.read_bytes() for p in self.parent.iterdir()}, before)
        write_export(result, self.destination)
        published = {p.name: p.read_bytes() for p in self.destination.iterdir()}
        self.assertEqual(set(published), {v2.WORKBOOK, v2.MANIFEST})
        with self.assertRaises(FileExistsError):
            write_export(result, self.destination)
        self.assertEqual({p.name: p.read_bytes() for p in self.destination.iterdir()}, published)
