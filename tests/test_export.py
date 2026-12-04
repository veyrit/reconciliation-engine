import hashlib
import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from types import MappingProxyType
from unittest.mock import patch

from openpyxl import load_workbook

from reconciliation import reconcile_csv
from reconciliation.core import Diagnostic
from reconciliation.export import write_export


FIXTURES = Path(__file__).parent / "fixtures" / "synthetic"
HEADER = b"txn_id,amount,currency\n"
WORKBOOK = "reconciliation.xlsx"
MANIFEST = "manifest.json"


def legacy_export_fixture(reconcile, left, right, *, date_fields=(), **settings):
    """Recreate the held result for the legacy writers' single key-as-date fixtures."""
    result = reconcile(left, right, **settings)
    if not date_fields:
        return result
    name, = date_fields
    item, = result.outcomes

    def dated(row):
        if row is None:
            return None
        return replace(row, dates=MappingProxyType({name: date.fromisoformat(row.fields[name])}))

    left_row, right_row = dated(item.left), dated(item.right)
    equal = None
    if left_row is not None and right_row is not None:
        equal = left_row.dates[name] == right_row.dates[name]
    item = replace(item, left=left_row, right=right_row, date_comparisons=MappingProxyType({name: equal}))
    return replace(result, outcomes=(item,), date_fields=date_fields)


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.parent = Path(self.enterContext(TemporaryDirectory()))
        self.left = self.parent / "left.csv"
        self.right = self.parent / "right.csv"
        self.destination = self.parent / "export"

    def reconcile(self, left, right, **settings):
        self.left.write_bytes(left)
        self.right.write_bytes(right)
        return reconcile_csv(self.left, self.right, **settings)

    def assert_sheet(self, sheet, headers, rows):
        actual_header, *actual_rows = sheet.values
        self.assertEqual(actual_header, headers)
        self.assertCountEqual(actual_rows, rows)
        for row in sheet.iter_rows():
            for cell in row:
                if isinstance(cell.value, str):
                    self.assertEqual(cell.data_type, "s", cell.coordinate)
                elif cell.value is not None:
                    self.assertIs(type(cell.value), int, cell.coordinate)
                    self.assertEqual(cell.data_type, "n", cell.coordinate)

    def assert_export(self, left, right, summary, outcomes, sources):
        self.assertCountEqual((p.name for p in self.destination.iterdir()), [WORKBOOK, MANIFEST])
        path = self.destination / WORKBOOK
        with closing(load_workbook(path, data_only=False)) as book:
            self.assertCountEqual(book.sheetnames, ["Summary", "Outcomes", "Source rows"])
            self.assert_sheet(book["Summary"], ("metric", "value"), summary.items())
            self.assert_sheet(book["Outcomes"], (
                "txn_id", "disposition", "left_ref", "right_ref",
                "pair_difference_cents", "contribution_cents",
            ), outcomes)
            self.assert_sheet(book["Source rows"], (
                "side", "ref", "txn_id", "amount", "currency",
            ), sources)

        manifest = json.loads((self.destination / MANIFEST).read_text(encoding="utf-8"))
        self.assertEqual(manifest, {
            "schema_version": 1,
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

    def test_worked_example_and_input_preservation(self):
        left = (FIXTURES / "example1_left.csv").read_bytes()
        right = (FIXTURES / "example1_right.csv").read_bytes()
        result = self.reconcile(left, right)
        write_export(result, self.destination)
        self.assert_export(left, right, {
            "currency": "USD", "tolerance_cents": 0, "left_total_cents": 18015,
            "right_total_cents": 17337, "ledger_difference_cents": 678,
            "left_row_count": 3, "right_row_count": 3, "outcome_count": 4,
        }, [
            ("TX-101", "Paired, equal amounts", "L1", "R3", 0, 0),
            ("TX-102", "Paired, changed amount", "L2", "R2", 63, 63),
            ("TX-103", "Quarantine, missing right counterpart", "L3", None, None, 1605),
            ("TX-104", "Quarantine, missing left counterpart", None, "R1", None, -990),
        ], [
            ("left", "L1", "TX-101", "125.40", "USD"),
            ("left", "L2", "TX-102", "38.70", "USD"),
            ("left", "L3", "TX-103", "16.05", "USD"),
            ("right", "R1", "TX-104", "9.90", "USD"),
            ("right", "R2", "TX-102", "38.07", "USD"),
            ("right", "R3", "TX-101", "125.40", "USD"),
        ])
        self.assertEqual(self.left.read_bytes(), left)
        self.assertEqual(self.right.read_bytes(), right)

    def test_changed_reordered_inputs_after_path_replacement(self):
        left = ("amount,currency,txn_id\r\n-0.25,USD,#N/A\r\n"
                "0001.0,USD,=clé+1\r\n-0.00,USD,TX-101\r\n").encode()
        right = ("txn_id,amount,currency\n TX-104 ,-0.50,USD\n"
                 "TX-101,0,USD\n=clé+1,1.02,USD").encode()
        result = self.reconcile(left, right, tolerance_cents=2)
        for path in (self.left, self.right):
            replacement = path.with_suffix(".next")
            replacement.write_bytes(b"unrelated replacement")
            replacement.replace(path)
        write_export(result, self.destination)
        self.assert_export(left, right, {
            "currency": "USD", "tolerance_cents": 2, "left_total_cents": 75,
            "right_total_cents": 52, "ledger_difference_cents": 23,
            "left_row_count": 3, "right_row_count": 3, "outcome_count": 4,
        }, [
            ("#N/A", "Quarantine, missing right counterpart", "L1", None, None, -25),
            ("=clé+1", "Paired, changed amount", "L2", "R3", -2, -2),
            ("TX-101", "Paired, equal amounts", "L3", "R2", 0, 0),
            (" TX-104 ", "Quarantine, missing left counterpart", None, "R1", None, 50),
        ], [
            ("left", "L1", "#N/A", "-0.25", "USD"),
            ("left", "L2", "=clé+1", "0001.0", "USD"),
            ("left", "L3", "TX-101", "-0.00", "USD"),
            ("right", "R1", " TX-104 ", "-0.50", "USD"),
            ("right", "R2", "TX-101", "0", "USD"),
            ("right", "R3", "=clé+1", "1.02", "USD"),
        ])
        for path in (self.left, self.right):
            self.assertEqual(path.read_bytes(), b"unrelated replacement")

    def assert_rejected(self, result):
        before = set(self.parent.iterdir())
        with self.assertRaises(ValueError):
            write_export(result, self.destination)
        self.assertEqual(set(self.parent.iterdir()), before)

    def test_missing_or_malformed_input_digests(self):
        result = self.reconcile(HEADER, HEADER)
        for side in ("left", "right"):
            for digest in (None, "f" * 63, "f" * 65, "A" * 64, "g" * 64, "f" * 64 + "\n"):
                with self.subTest(side=side, digest=digest):
                    self.assert_rejected(replace(result, **{f"{side}_input_sha256": digest}))

    def test_incomplete_amounts_and_unrepresented_fields(self):
        valid = HEADER + b"A,1.00,USD\n"
        cases = [
            (HEADER + b"A,1.230,USD\n", valid, {}),
            (HEADER + b"A,,USD\n", HEADER + b"A,,USD\n", {}),
            (HEADER + b"A,1.00,EUR\n", valid, {}),
            (valid, b"txn_id,amount,currency,memo\nA,1.00,USD,keep this\n", {}),
            (HEADER + b"2026-01-01,1,USD\n", HEADER + b"2026-01-01,1,USD\n",
             {"date_fields": ("txn_id",)}),
        ]
        for left, right, settings in cases:
            with self.subTest(left=left, right=right, settings=settings):
                self.assert_rejected(legacy_export_fixture(self.reconcile, left, right, **settings))

    def test_composite_key_and_diagnostics_on_complete_rows(self):
        data = HEADER + b"A,1,USD\n"
        result = self.reconcile(data, data)
        pair, = result.outcomes
        issue = Diagnostic("left", "L1", "txn_id", "A", "needs review")
        for outcome in (
            replace(pair, txn_id=("A", "B")),
            replace(pair, diagnostics=(issue,)),
            replace(pair, left=replace(pair.left, diagnostics=(issue,))),
        ):
            with self.subTest(outcome=outcome):
                self.assert_rejected(replace(result, outcomes=(outcome,)))

    def test_largest_supported_positive_and_negative_integer_cells(self):
        limit = 999_999_999_999_999
        left = HEADER + b"A,9999999999999.99,USD\nB,-9999999999999.99,USD\n"
        result = self.reconcile(left, HEADER, tolerance_cents=limit)
        write_export(result, self.destination)
        self.assert_export(left, HEADER, {
            "currency": "USD", "tolerance_cents": limit, "left_total_cents": 0,
            "right_total_cents": 0, "ledger_difference_cents": 0,
            "left_row_count": 2, "right_row_count": 0, "outcome_count": 2,
        }, [
            ("A", "Quarantine, missing right counterpart", "L1", None, None, limit),
            ("B", "Quarantine, missing right counterpart", "L2", None, None, -limit),
        ], [
            ("left", "L1", "A", "9999999999999.99", "USD"),
            ("left", "L2", "B", "-9999999999999.99", "USD"),
        ])

    def test_out_of_range_numeric_cells(self):
        cases = {
            "outcomes with cancellation": (
                b"A,10000000000000.01,USD\nB,-10000000000000.01,USD\n",
                b"A,0,USD\nB,0,USD\n", 0,
            ),
            "ledger total": (b"A,9999999999999.99,USD\nB,0.01,USD\n", b"", 0),
            "ledger difference": (b"A,9999999999999.99,USD\n", b"B,-0.01,USD\n", 0),
            "tolerance": (b"", b"", 1_000_000_000_000_000),
        }
        for name, (left_rows, right_rows, tolerance) in cases.items():
            with self.subTest(name=name):
                result = self.reconcile(
                    HEADER + left_rows, HEADER + right_rows, tolerance_cents=tolerance,
                )
                self.assert_rejected(result)

    def test_unrepresentable_text(self):
        for name, txn_id in (
            ("overlong ID", "a" * 32768),
            ("overlong UTF-16", "😀" * 16384),
            ("XML control", "A\x00B"),
            ("XML noncharacter", "A\uffffB"),
            ("carriage return", "A\rB"),
        ):
            with self.subTest(name=name):
                left = HEADER + f'"{txn_id}",1,USD\n'.encode()
                self.assert_rejected(self.reconcile(left, HEADER))
        with self.subTest(name="overlong raw amount"):
            left = HEADER + b"A," + b"0" * 32768 + b",USD\n"
            self.assert_rejected(self.reconcile(left, HEADER))

    def test_occupied_destinations_and_missing_parent(self):
        result = self.reconcile(HEADER, HEADER)
        empty = self.parent / "empty"
        empty.mkdir()
        full = self.parent / "full"
        full.mkdir()
        sentinel = full / MANIFEST
        sentinel.write_bytes(b"already here")
        link = self.parent / "link"
        link.symlink_to(full, target_is_directory=True)
        missing = self.parent / "missing"
        dangling = self.parent / "dangling"
        dangling.symlink_to(missing)
        for occupied in (empty, full, self.left, link, dangling):
            with self.subTest(occupied=occupied.name), self.assertRaises(FileExistsError):
                write_export(result, occupied)
        self.assertEqual(list(empty.iterdir()), [])
        self.assertEqual(list(full.iterdir()), [sentinel])
        self.assertEqual(sentinel.read_bytes(), b"already here")
        self.assertEqual(self.left.read_bytes(), HEADER)
        self.assertEqual(link.readlink(), full)
        self.assertEqual(dangling.readlink(), missing)
        with self.assertRaises(FileNotFoundError):
            write_export(result, missing / "export")
        self.assertFalse(missing.exists())

    def test_only_one_writer_owns_the_destination(self):
        result = self.reconcile(HEADER + b"A,0,USD\n", HEADER)
        start = Barrier(2)

        def publish():
            start.wait()
            try:
                write_export(result, self.destination)
            except FileExistsError:
                return "occupied"
            return "published"

        with ThreadPoolExecutor(max_workers=2) as pool:
            writers = [pool.submit(publish) for _ in range(2)]
            results = [writer.result() for writer in writers]
        self.assertCountEqual(results, ["occupied", "published"])
        manifest = json.loads((self.destination / MANIFEST).read_text(encoding="utf-8"))
        self.assertEqual(manifest["workbook"]["sha256"],
                         hashlib.sha256((self.destination / WORKBOOK).read_bytes()).hexdigest())

    def test_partial_manifest_failure_cleans_up_and_allows_retry(self):
        result = self.reconcile(HEADER + b"A,1.25,USD\n", HEADER)
        sibling = self.parent / WORKBOOK
        sibling.write_bytes(b"existing workbook")
        before = {path: path.read_bytes() for path in self.parent.iterdir()}

        def fail(manifest, stream, **kwargs):
            self.assertRegex(manifest["workbook"]["sha256"], r"\A[0-9a-f]{64}\Z")
            stream.write('{"schema_version":')
            stream.flush()
            self.assertFalse((self.destination / MANIFEST).exists())
            raise OSError("simulated write failure")

        with patch("json.dump", side_effect=fail), self.assertRaisesRegex(OSError, "simulated"):
            write_export(result, self.destination)
        self.assertEqual({path: path.read_bytes() for path in self.parent.iterdir()}, before)
        write_export(result, self.destination)
        self.assertCountEqual((p.name for p in self.destination.iterdir()), [WORKBOOK, MANIFEST])
