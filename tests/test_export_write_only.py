import json
import tempfile
import unittest
from collections import Counter
from contextlib import closing, contextmanager
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from openpyxl.worksheet import _writer as sheet_writer
from openpyxl.worksheet._write_only import WriteOnlyWorksheet

from reconciliation import reconcile_csv
from reconciliation.export import write_export
from reconciliation.export_rows import worksheets
from tests.test_export import MANIFEST, WORKBOOK


LEFT_HEADER = b"txn_id,amount,currency,day\n"
RIGHT_HEADER = b"day,currency,amount,txn_id,#VALUE!,\n"
LEFT = LEFT_HEADER + (
    b"=A1,001.00,USD,2024-06-01\n#N/A,,USD,2024-06-02\nSolo,-1.25,USD,2024-06-03\n"
)
RIGHT = RIGHT_HEADER + (
    b"2024-06-01,USD,0.01,=A1,=1+2,\n2024-06-05,USD,0,#N/A,#REF!,  \n"
)


class WriteOnlyExportTests(unittest.TestCase):
    def setUp(self):
        self.parent = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.left = self.parent / "left.csv"
        self.right = self.parent / "right.csv"
        self.destination = self.parent / "export"
        self.scratch = self.parent / "tmp"
        self.scratch.mkdir()
        self.enterContext(patch.object(tempfile, "tempdir", str(self.scratch)))

    def reconcile(self, left=LEFT, right=RIGHT, *, date_fields=("day",)):
        self.left.write_bytes(left)
        self.right.write_bytes(right)
        return reconcile_csv(self.left, self.right, date_fields=date_fields)

    def assert_rollback(self, left, right):
        self.assertEqual(set(self.parent.iterdir()), {self.left, self.right, self.scratch})
        self.assertEqual(list(self.scratch.iterdir()), [])
        self.assertEqual((self.left.read_bytes(), self.right.read_bytes()), (left, right))

    def test_full_workbook_in_both_reader_modes(self):
        write_export(self.reconcile(), self.destination, profile="full")
        expected = {
            "Summary": [
                ("metric", "value"), ("currency", "USD"), ("tolerance_cents", 0),
                ("left_total_cents", None), ("right_total_cents", 1), ("ledger_difference_cents", None),
                ("left_row_count", 3), ("right_row_count", 2), ("outcome_count", 3),
                ("left_known_subtotal_cents", -25), ("right_known_subtotal_cents", 1),
                ("left_usable_row_count", 2), ("right_usable_row_count", 2),
            ],
            "Outcomes": [
                ("txn_id", "disposition", "left_ref", "right_ref", "pair_difference_cents",
                 "contribution_cents", "amount_status"),
                ("#N/A", "Linked exception, missing left amount", "L2", "R2", None, None, None),
                ("=A1", "Paired, changed amount", "L1", "R1", 99, 99, "outside tolerance"),
                ("Solo", "Quarantine, missing right counterpart", "L3", None, None, -125, None),
            ],
            "Source rows": [
                ("side", "source_ref", "txn_id", "amount", "currency", "day", "#VALUE!", None),
                ("left", "L2", "#N/A", None, "USD", "2024-06-02", None, None),
                ("right", "R2", "#N/A", "0", "USD", "2024-06-05", "#REF!", "  "),
                ("left", "L1", "=A1", "001.00", "USD", "2024-06-01", None, None),
                ("right", "R1", "=A1", "0.01", "USD", "2024-06-01", "=1+2", None),
                ("left", "L3", "Solo", "-1.25", "USD", "2024-06-03", None, None),
            ],
            "Diagnostics": [
                ("side", "source_ref", "field", "raw_value", "reason"),
                ("left", "L2", "amount", None, "missing amount"),
            ],
            "Date comparisons": [
                ("left_ref", "right_ref", "field", "equal"),
                ("L2", "R2", "day", False), ("L1", "R1", "day", True), ("L3", None, "day", None),
            ],
        }
        widths = {
            "Summary": (28, 22), "Outcomes": (24, 44, 14, 14, 24, 23, 22),
            "Source rows": (12, 14, 24, 24, 12, 24, 24, 24),
            "Diagnostics": (12, 14, 18, 24, 30), "Date comparisons": (14, 14, 24, 12),
        }
        types = {str: "s", int: "n", bool: "b", type(None): "n"}
        path = self.destination / WORKBOOK
        for read_only in (True, False):
            with self.subTest(read_only=read_only), closing(load_workbook(path, read_only=read_only)) as book:
                self.assertEqual(book.sheetnames, list(expected))
                for sheet in book:
                    rows = expected[sheet.title]
                    self.assertEqual((sheet.max_row, sheet.max_column), (len(rows), len(rows[0])))
                    for cells, values in zip(sheet.rows, rows, strict=True):
                        self.assertEqual(tuple(c.value for c in cells), values, sheet.title)
                        self.assertEqual(tuple(c.data_type for c in cells), tuple(types[type(v)] for v in values))
                    if not read_only:
                        self.assertEqual(sheet.freeze_panes, "A2")
                        self.assertIsNone(sheet.auto_filter.ref)
                        for cell, width in zip(sheet[1], widths[sheet.title], strict=True):
                            self.assertTrue(cell.font.bold)
                            self.assertEqual(cell.font.color.rgb, "00FFFFFF")
                            self.assertEqual(cell.fill.patternType, "solid")
                            self.assertEqual(cell.fill.fgColor.rgb, "00274762")
                            self.assertEqual(sheet.column_dimensions[cell.column_letter].width, width)
                        self.assertFalse(any(cell.has_style for cell in sheet[2]))
        manifest = json.loads((self.destination / MANIFEST).read_bytes())
        self.assertEqual(manifest["workbook"]["sha256"], sha256(path.read_bytes()).hexdigest())
        self.assertEqual(manifest["inputs"], {
            "left": {"sha256": sha256(LEFT).hexdigest()}, "right": {"sha256": sha256(RIGHT).hexdigest()},
        })
        self.assertEqual(manifest["diagnostics"][0]["raw_value"], "")

    def test_header_only_source_at_excel_column_limit(self):
        # Four required/declared fields, optional names, one empty name and two metadata columns.
        optional = ",".join(f"field{i}" for i in range(16_377))
        header = f"txn_id,amount,currency,day,{optional},\n".encode()
        write_export(self.reconcile(header, LEFT_HEADER), self.destination, profile="full")
        for read_only in (True, False):
            with closing(load_workbook(self.destination / WORKBOOK, read_only=read_only)) as book:
                for title, width in (("Outcomes", 7), ("Source rows", 16_384),
                                     ("Diagnostics", 5), ("Date comparisons", 4)):
                    sheet = book[title]
                    self.assertEqual((sheet.max_row, sheet.max_column), (1, width))
                    self.assertEqual(sheet.calculate_dimension(), f"A1:{get_column_letter(width)}1")
                    row, = sheet.values
                    self.assertEqual(len(row), width)
                    if title == "Source rows":
                        self.assertEqual(row[-2:], ("field16376", None))

    def test_sheet_bodies_are_consumed_as_rows_are_appended(self):
        result = self.reconcile()
        appended = Counter()
        append = WriteOnlyWorksheet.append

        def record_append(sheet, row):
            append(sheet, row)
            appended[sheet.title] += 1

        def observed_rows(table):
            for number, row in enumerate(table.rows, 1):
                # The header and each preceding body row must already be in the XML stream.
                self.assertEqual(appended[table.title], number, table.title)
                yield row
            self.assertEqual(appended[table.title], table.count + 1, table.title)

        def observed_sheets(result, manifest):
            for table in worksheets(result, manifest):
                yield replace(table, rows=observed_rows(table))

        with patch.object(WriteOnlyWorksheet, "append", record_append), \
                patch("reconciliation.export.worksheets", side_effect=observed_sheets) as plan:
            write_export(result, self.destination, profile="full")
        plan.assert_called_once()
        self.assertEqual(appended, {"Summary": 13, "Outcomes": 4, "Source rows": 6,
                                    "Diagnostics": 2, "Date comparisons": 4})

    def test_legacy_source_dimensions_and_limits_use_actual_rows(self):
        header = b"txn_id,amount,currency\n"
        data = header + b"A,0,USD\nB,0,USD\nC,0,USD\nD,0,USD\n"
        exact = self.reconcile(data, data, date_fields=())
        # Legacy callers can supply coverage independently of the source references.
        understated = replace(exact, left_coverage=(0, 0), right_coverage=(0, 0))
        with patch("reconciliation.export._MAX_DATA_ROWS", 8):
            overflow = self.reconcile(data + b"E,0,USD\n", data, date_fields=())
            with self.assertRaisesRegex(ValueError, "Source rows.*row limit"):
                write_export(replace(overflow, left_coverage=(0, 0)), self.destination)
            self.assert_rollback(data + b"E,0,USD\n", data)
            write_export(understated, self.destination)
        with closing(load_workbook(self.destination / WORKBOOK, read_only=True)) as book:
            sheet = book["Source rows"]
            self.assertEqual((sheet.max_row, sheet.max_column), (9, 5))
            self.assertEqual([row[1] for row in sheet.values],
                             ["ref", "L1", "R1", "L2", "R2", "L3", "R3", "L4", "R4"])

    def test_late_unrepresentable_source_text_releases_tempfiles(self):
        bad = RIGHT.replace(b"=1+2", b"literal_x000A_")
        with self.assertRaisesRegex(ValueError, "Source rows.*_x000A_"):
            write_export(self.reconcile(LEFT, bad), self.destination, profile="full")
        self.assert_rollback(LEFT, bad)
        write_export(self.reconcile(), self.destination, profile="full")
        self.assertTrue((self.destination / MANIFEST).is_file())
        self.assertEqual(list(self.scratch.iterdir()), [])

    def test_xml_error_in_a_partial_row_closes_started_streams(self):
        result = self.reconcile()
        streams = []
        xmlfile, write_cell = sheet_writer.xmlfile, sheet_writer.write_cell

        @contextmanager
        def tracked_xml(path):
            with open(path, "wb") as stream:
                streams.append(stream)
                with xmlfile(stream) as xml:
                    yield xml

        def interrupt(xml, sheet, cell, styled):
            if sheet.title == "Source rows" and cell.coordinate == "D4":
                raise OSError("interrupted source cell")
            write_cell(xml, sheet, cell, styled)

        with (
            patch.object(sheet_writer, "xmlfile", tracked_xml),
            patch.object(sheet_writer, "write_cell", interrupt),
            self.assertRaisesRegex(OSError, "interrupted source cell"),
        ):
            write_export(result, self.destination, profile="full")
        self.assertGreaterEqual(len(streams), 3)
        self.assertTrue(all(stream.closed for stream in streams))
        self.assert_rollback(LEFT, RIGHT)
        write_export(result, self.destination, profile="full")
        with closing(load_workbook(self.destination / WORKBOOK, read_only=True)) as book:
            self.assertEqual(book["Source rows"]["D4"].value, "001.00")

    def test_partial_zip_failure_closes_archive_and_releases_destination(self):
        result = self.reconcile()
        archives = []
        write = ZipFile.write

        def interrupt(archive, filename, arcname, *args, **kwargs):
            if arcname == "xl/worksheets/sheet2.xml":
                self.assertIn("xl/worksheets/sheet1.xml", archive.namelist())
                archives.append(archive)
                raise OSError("interrupted sheet archive")
            return write(archive, filename, arcname, *args, **kwargs)

        with patch.object(ZipFile, "write", interrupt), self.assertRaisesRegex(OSError, "interrupted sheet"):
            write_export(result, self.destination, profile="full")
        archive, = archives
        self.assertIsNone(archive.fp)
        self.assert_rollback(LEFT, RIGHT)
        write_export(result, self.destination, profile="full")
        saved = {p.name: p.read_bytes() for p in self.destination.iterdir()}
        self.assertEqual(set(saved), {MANIFEST, WORKBOOK})
        self.assertEqual(json.loads(saved[MANIFEST])["workbook"]["sha256"], sha256(saved[WORKBOOK]).hexdigest())
        with self.assertRaises(FileExistsError):
            write_export(result, self.destination, profile="full")
        self.assertEqual({p.name: p.read_bytes() for p in self.destination.iterdir()}, saved)
        self.assertEqual(list(self.scratch.iterdir()), [])
