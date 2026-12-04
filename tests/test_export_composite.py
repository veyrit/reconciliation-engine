import hashlib
import json
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from openpyxl import load_workbook

from reconciliation import reconcile_csv
from reconciliation.core import ACCOUNT_REF_FIELDS, Reconciliation, compare_rows
from reconciliation.export import write_export
from tests.test_example2 import LEFT, RIGHT
from tests.test_export import legacy_export_fixture


HEADER = b"account,ref,amount,currency\n"
OUTCOME_HEADER = (
    "account", "ref", "disposition", "left_ref", "right_ref",
    "pair_difference_cents", "contribution_cents",
)
SOURCE_HEADER = ("side", "source_ref", "account", "ref", "amount", "currency")
WORKBOOK = "reconciliation.xlsx"
MANIFEST = "manifest.json"


class CompositeExportTests(unittest.TestCase):
    def setUp(self):
        self.parent = Path(self.enterContext(TemporaryDirectory()))
        self.left = self.parent / "left.csv"
        self.right = self.parent / "right.csv"
        self.destination = self.parent / "export"

    def reconcile(self, left, right, **settings):
        self.left.write_bytes(left)
        self.right.write_bytes(right)
        return reconcile_csv(self.left, self.right, key_fields=ACCOUNT_REF_FIELDS, **settings)

    def assert_export(self, left, right, totals, outcomes, sources, tolerance=0):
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
            "Outcomes": (OUTCOME_HEADER, outcomes),
            "Source rows": (SOURCE_HEADER, sources),
        }
        self.assertCountEqual((p.name for p in self.destination.iterdir()), [WORKBOOK, MANIFEST])
        path = self.destination / WORKBOOK
        with closing(load_workbook(path, data_only=False)) as book:
            self.assertEqual(book.sheetnames, list(sheets))
            for name, (header, rows) in sheets.items():
                sheet = book[name]
                actual_header, *actual_rows = sheet.values
                self.assertEqual(actual_header, header, name)
                self.assertCountEqual(actual_rows, rows, name)
                for row in sheet.iter_rows():
                    for cell in row:
                        if isinstance(cell.value, str):
                            self.assertEqual(cell.data_type, "s", cell.coordinate)
                        elif cell.value is not None:
                            self.assertIs(type(cell.value), int, cell.coordinate)
                            self.assertEqual(cell.data_type, "n", cell.coordinate)

        manifest = json.loads((self.destination / MANIFEST).read_text(encoding="utf-8"))
        self.assertEqual(manifest, {
            "schema_version": 2,
            "key_fields": ["account", "ref"],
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

    def assert_rejected(self, result):
        before = set(self.parent.iterdir())
        with self.assertRaises(ValueError):
            write_export(result, self.destination)
        self.assertEqual(set(self.parent.iterdir()), before)

    def test_worked_example_and_output_preservation(self):
        left, right = LEFT.read_bytes(), RIGHT.read_bytes()
        result = self.reconcile(left, right)
        write_export(result, self.destination)
        duplicate = "Quarantine, duplicate key on left (2 left, 1 right)"
        self.assert_export(left, right, (2425, 1925, 500), [
            ("A", "B|C", "Paired, equal amounts", "L2", "R1", 0, 0),
            ("A|B", "C", duplicate, "L1", None, None, 1200),
            ("A|B", "C", duplicate, "L3", None, None, 500),
            ("A|B", "C", duplicate, None, "R2", None, -1200),
        ], [
            ("left", "L1", "A|B", "C", "12.00", "USD"),
            ("left", "L2", "A", "B|C", "7.25", "USD"),
            ("left", "L3", "A|B", "C", "5.00", "USD"),
            ("right", "R1", "A", "B|C", "7.25", "USD"),
            ("right", "R2", "A|B", "C", "12.00", "USD"),
        ])
        published = {p.name: p.read_bytes() for p in self.destination.iterdir()}
        with self.assertRaises(FileExistsError):
            write_export(result, self.destination)
        self.assertEqual({p.name: p.read_bytes() for p in self.destination.iterdir()}, published)
        self.assertEqual((self.left.read_bytes(), self.right.read_bytes()), (left, right))

    def test_swapped_example(self):
        left, right = RIGHT.read_bytes(), LEFT.read_bytes()
        write_export(self.reconcile(left, right), self.destination)
        duplicate = "Quarantine, duplicate key on right (1 left, 2 right)"
        self.assert_export(left, right, (1925, 2425, -500), [
            ("A", "B|C", "Paired, equal amounts", "L1", "R2", 0, 0),
            ("A|B", "C", duplicate, "L2", None, None, 1200),
            ("A|B", "C", duplicate, None, "R1", None, -1200),
            ("A|B", "C", duplicate, None, "R3", None, -500),
        ], [
            ("left", "L1", "A", "B|C", "7.25", "USD"),
            ("left", "L2", "A|B", "C", "12.00", "USD"),
            ("right", "R1", "A|B", "C", "12.00", "USD"),
            ("right", "R2", "A", "B|C", "7.25", "USD"),
            ("right", "R3", "A|B", "C", "5.00", "USD"),
        ])

    def test_literal_components_and_original_hashes_after_input_replacement(self):
        left = HEADER + b"=1+1,#N/A,0007.2,USD\n padded , \t ,0,USD\n"
        right = b"currency,ref,account,amount\r\nUSD, \t , padded ,-0.00\r\nUSD,#N/A,=1+1,7.21"
        result = self.reconcile(left, right, tolerance_cents=1)
        for path in (self.left, self.right):
            path.write_bytes(b"replacement")
        write_export(result, self.destination)
        self.assert_export(left, right, (720, 721, -1), [
            ("=1+1", "#N/A", "Paired, changed amount", "L1", "R2", -1, -1),
            (" padded ", " \t ", "Paired, equal amounts", "L2", "R1", 0, 0),
        ], [
            ("left", "L1", "=1+1", "#N/A", "0007.2", "USD"),
            ("left", "L2", " padded ", " \t ", "0", "USD"),
            ("right", "R1", " padded ", " \t ", "-0.00", "USD"),
            ("right", "R2", "=1+1", "#N/A", "7.21", "USD"),
        ], tolerance=1)
        self.assertEqual((self.left.read_bytes(), self.right.read_bytes()), (b"replacement",) * 2)

    def test_header_only_result_uses_declared_profile(self):
        right = b"currency,ref,account,amount\r\n"
        result = self.reconcile(HEADER, right)
        self.assertEqual(result.key_fields, ("account", "ref"))
        write_export(result, self.destination)
        self.assert_export(HEADER, right, (0, 0, 0), [], [])

    def test_row_only_result_needs_input_hashes(self):
        rows_only = compare_rows([], [], ACCOUNT_REF_FIELDS)
        self.assertEqual(rows_only.key_fields, ("account", "ref"))
        self.assertIsNone(rows_only.left_input_sha256)
        self.assertIsNone(rows_only.right_input_sha256)
        self.assert_rejected(rows_only)
        left_hash = hashlib.sha256(HEADER).hexdigest()
        self.assert_rejected(replace(rows_only, left_input_sha256=left_hash))

    def test_existing_positional_result_defaults_to_scalar(self):
        left = hashlib.sha256(b"txn_id,amount,currency\n").hexdigest()
        right = hashlib.sha256(b"currency,amount,txn_id\n").hexdigest()
        result = Reconciliation((), 0, 0, (0, 0), (0, 0), 0, left, right)
        self.assertEqual(result.key_fields, ("txn_id",))
        write_export(result, self.destination)
        manifest = json.loads((self.destination / MANIFEST).read_text(encoding="utf-8"))
        self.assertEqual(manifest["schema_version"], 1)
        self.assertNotIn("key_fields", manifest)
        self.assertEqual(manifest["inputs"], {"left": {"sha256": left}, "right": {"sha256": right}})

    def test_unsupported_declarations_and_mixed_outcome_shapes(self):
        empty = self.reconcile(HEADER, HEADER)
        for fields in (("ref", "account"), ("account",), ()):
            with self.subTest(fields=fields):
                self.assert_rejected(replace(empty, key_fields=fields))

        data = HEADER + b"A,B,1,USD\nC,D,2,USD\n"
        result = self.reconcile(data, data)
        first, second = result.outcomes
        for key in ("C|D", ("C",), ("C", "D", "E"), ["C", "D"], ("C", 1)):
            with self.subTest(key=key):
                self.assert_rejected(replace(result, outcomes=(first, replace(second, txn_id=key))))

    def test_each_source_key_must_match_the_outcome(self):
        data = HEADER + b"A,B|C,1,USD\n"
        result = self.reconcile(data, data)
        pair, = result.outcomes
        for side in ("left", "right"):
            row = getattr(pair, side)
            for fields in (
                {**row.fields, "account": "A|B", "ref": "C"},
                {**row.fields, "account": "B|C", "ref": "A"},
                {"account": "A", "amount": "1", "currency": "USD"},
            ):
                with self.subTest(side=side, fields=fields):
                    changed = replace(pair, **{side: replace(row, fields=fields)})
                    self.assert_rejected(replace(result, outcomes=(changed,)))

    def test_incomplete_components(self):
        for key in (b",B", b"A,", b"   ,B", b"A,   "):
            with self.subTest(key=key):
                self.assert_rejected(self.reconcile(HEADER + key + b",,USD\n", HEADER))

    def test_unrepresentable_composite_data(self):
        for label, left, settings in (
            ("oversized ref", HEADER + b"A," + b"x" * 32768 + b",1,USD\n", {}),
            ("invalid XML in account", HEADER + b"A\x00,B,1,USD\n", {}),
            ("oversized cents", HEADER + b"A,B,10000000000000.00,USD\n", {}),
            ("unpriced", HEADER + b"A,B,,USD\n", {}),
            ("currency", HEADER + b"A,B,1,EUR\n", {}),
            ("extra field", b"account,ref,amount,currency,memo\nA,B,1,USD,keep\n", {}),
            ("declared date", HEADER + b"A,2026-12-04,1,USD\n", {"date_fields": ("ref",)}),
        ):
            with self.subTest(label=label):
                self.assert_rejected(legacy_export_fixture(self.reconcile, left, HEADER, **settings))
