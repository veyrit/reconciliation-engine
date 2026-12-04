import json
import subprocess
import sys
import unittest
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from openpyxl import load_workbook

from tests.test_export import HEADER, MANIFEST, WORKBOOK
from tests.test_export_batch_b import DATES, ISSUE, OUTCOME, pair, quarantine


ROOT = Path(__file__).resolve().parents[1]
LEFT = b"txn_id,amount,currency\r\nZ,5.00,USD\r\nA,-1.00,USD\r\n"
RIGHT = b"currency,txn_id,amount\nUSD,A,-0.99\nUSD,B,0.25\nUSD,Z,5.00"


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-B", "-m", "reconciliation.cli", *args],
        cwd=ROOT, capture_output=True, text=True, timeout=30,
    )


def tree(parent):
    """Include directory entries, hidden drafts and the bytes of every existing file."""
    return {path.relative_to(parent): path.read_bytes() if path.is_file() else None
            for path in parent.rglob("*")}


class CliTests(unittest.TestCase):
    def ledgers(self, left=LEFT, right=RIGHT):
        self.parent = Path(self.enterContext(TemporaryDirectory()))
        first, second = self.parent / "first.csv", self.parent / "second.csv"
        first.write_bytes(left)
        second.write_bytes(right)
        return first, second, self.parent / "report"

    def assert_failure(self, args, code, *details):
        before = tree(self.parent)
        process = run_cli(*args)
        self.assertEqual(process.returncode, code, process.stderr)
        self.assertEqual(process.stdout, "")
        self.assertNotIn("Traceback", process.stderr)
        self.assertNotIn("SYNTHETIC-ROW-MARKER", process.stderr)
        lines = process.stderr.strip().splitlines()
        self.assertTrue(lines)
        self.assertLessEqual(len(lines), 10, process.stderr)
        for detail in details:
            self.assertIn(str(detail).lower(), lines[-1].lower())
        self.assertEqual(tree(self.parent), before)

    def publish(self, left, right, *options):
        first, second, output = self.ledgers(left, right)
        process = run_cli(first, second, output, *options)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(process.stderr, "")
        self.assertEqual(set(self.parent.iterdir()), {first, second, output})
        self.assertEqual((first.read_bytes(), second.read_bytes()), (left, right))
        self.assertEqual({p.name for p in output.iterdir()}, {WORKBOOK, MANIFEST})

        path = output / WORKBOOK
        with closing(load_workbook(path, read_only=True)) as book:
            sheets = {sheet.title: list(sheet.values) for sheet in book}
        manifest = json.loads((output / MANIFEST).read_bytes())
        self.assertNotEqual(left, right)
        self.assertEqual(manifest["inputs"], {
            "left": {"sha256": sha256(left).hexdigest()},
            "right": {"sha256": sha256(right).hexdigest()},
        })
        self.assertEqual(manifest["workbook"], {
            "filename": WORKBOOK, "sha256": sha256(path.read_bytes()).hexdigest(),
        })
        return manifest, sheets

    def assert_full_result(self, manifest, sheets, *, keys, dates, tolerance, totals,
                           outcomes, diagnostics=()):
        self.assertEqual(manifest["schema_version"], 4)
        self.assertEqual(manifest["key_fields"], list(keys))
        self.assertEqual(manifest["date_fields"], list(dates))
        self.assertCountEqual(manifest["outcomes"], outcomes)
        self.assertCountEqual(manifest["diagnostics"],
                              [dict(zip(ISSUE, row, strict=True)) for row in diagnostics])

        metrics = ("tolerance_cents", "left_total_cents", "right_total_cents",
                   "ledger_difference_cents")
        for summary in (manifest["summary"], dict(sheets["Summary"][1:])):
            self.assertEqual(tuple(summary[name] for name in metrics), (tolerance, *totals))
        header, *rows = sheets["Outcomes"]
        self.assertEqual(header, (*keys, *OUTCOME))
        self.assertCountEqual(rows, [
            (*item["key"], *(item[name] for name in OUTCOME)) for item in outcomes
        ])
        header, *rows = sheets["Diagnostics"]
        self.assertEqual(header, ISSUE)
        self.assertCountEqual(rows, diagnostics)
        header, *rows = sheets["Date comparisons"]
        self.assertEqual(header, DATES)
        self.assertEqual(len(rows), len(outcomes) * len(dates))
        for item in outcomes:
            refs = (item["left_ref"], item["right_ref"])
            self.assertEqual([row[2:] for row in rows if row[:2] == refs],
                             [(name or None, item["date_comparisons"][name]) for name in dates])

    def test_defaults(self):
        manifest, sheets = self.publish(LEFT, RIGHT)
        self.assert_full_result(
            manifest, sheets, keys=("txn_id",), dates=(), tolerance=0, totals=(400, 426, -26),
            outcomes=[
                pair("Z", "L1", "R3", "Paired, equal amounts", 0, "equal"),
                pair("A", "L2", "R1", "Paired, changed amount", -1, "outside tolerance"),
                quarantine("B", "R2", "Quarantine, missing left counterpart", -25),
            ],
        )

    def test_composite_keys_ordered_dates_and_inclusive_tolerance(self):
        left = (b"ref,,currency,account,amount, posted_on \r\n"
                b"C,2026-05-01,USD,A|B,2.00,2026-04-30\r\n"
                b"B|C,2026-05-03,USD,A,-0.50,2026-05-01\r\n"
                b"R,2026-05-05,USD,E,0.01,2026-05-02\r\n")
        right = (b"account, posted_on ,ref,amount,currency,\n"
                 b"A,2026-05-01,B|C,-0.53,USD,2026-05-04\n"
                 b"A|B,2026-04-31,C,2.02,USD,2026-05-01\n"
                 b"E,2026-05-02,R,0.00,USD,2026-05-05")
        manifest, sheets = self.publish(
            left, right, "--key-field", "account", "--date-field", " posted_on ",
            "--key-field", "ref", "--date-field", "", "--tolerance-cents", "2", "--profile", "full",
        )
        self.assert_full_result(
            manifest, sheets, keys=("account", "ref"), dates=(" posted_on ", ""),
            tolerance=2, totals=(151, 149, 2),
            outcomes=[
                pair(("A|B", "C"), "L1", "R2", "Linked exception", -2, "within tolerance",
                     **{" posted_on ": None, "": True}),
                pair(("A", "B|C"), "L2", "R1", "Paired, changed amount", 3, "outside tolerance",
                     **{" posted_on ": True, "": False}),
                pair(("E", "R"), "L3", "R3", "Paired, changed amount", 1, "within tolerance",
                     **{" posted_on ": True, "": True}),
            ],
            diagnostics=[("right", "R2", " posted_on ", "2026-04-31", "invalid date")],
        )

    def test_legacy_uses_the_schema_selected_by_the_exporter(self):
        for schema, keys, left, right, outcome in (
            (1, ("txn_id",), HEADER + b"A,1.01,USD\n", HEADER + b"A,1,USD\n",
             ("A", "Paired, changed amount", "L1", "R1", 1, 1)),
            (2, ("account", "ref"), b"account,ref,amount,currency\nX,R,2.00,USD\n",
             b"ref,account,currency,amount\nR,X,USD,2.02\n",
             ("X", "R", "Paired, changed amount", "L1", "R1", -2, -2)),
            (3, ("txn_id",), HEADER + b"A,,USD\n", HEADER + b"A,0,USD\n",
             ("A", "Linked exception, missing left amount", "L1", "R1", None, None)),
        ):
            with self.subTest(schema=schema):
                options = ["--profile", "legacy"]
                for key in keys:
                    options.extend(("--key-field", key))
                manifest, sheets = self.publish(left, right, *options)
                self.assertEqual(manifest["schema_version"], schema)
                self.assertEqual(sheets["Outcomes"], [(*keys, *OUTCOME[:-1]), outcome])

    def test_help(self):
        process = run_cli("--help")
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(process.stderr, "")
        help_text = " ".join(process.stdout.lower().split())
        for term in ("left", "right", "output", "--key-field", "--date-field", "--tolerance-cents",
                     "--profile", "txn_id (default)", "account then ref", "no date fields",
                     "whole cents (default 0)", "full (default)", "legacy"):
            self.assertIn(term, help_text)
        for code, meaning in ((0, "publish"), (2, "argument"), (3, "input"), (4, "export")):
            self.assertRegex(process.stdout.lower(), rf"(?m)^ *{code}\b.*{meaning}")

    def test_wrong_arguments(self):
        paths = self.ledgers()
        for args, detail in (
            (paths[:2], "output"), ((*paths, "extra"), "extra"),
            ((*paths, "--unknown"), "--unknown"), ((*paths, "--date-field"), "--date-field"),
            ((*paths, "--profile", "v2"), "v2"),
        ):
            with self.subTest(args=args):
                self.assert_failure(args, 2, detail)

    def test_invalid_declarations_and_tolerances(self):
        for options, details in (
            (("--key-field", "ref", "--key-field", "account"), ("key", "ref", "account")),
            (("--key-field", "account"), ("key", "account")),
            (("--key-field", " txn_id "), ("key", " txn_id ")),
            (("--date-field", "posted", "--date-field", "posted"), ("duplicate", "posted")),
            (("--date-field", "txn_id"), ("overlap", "txn_id")),
            (("--date-field", "amount"), ("overlap", "amount")),
            (("--date-field", "currency"), ("overlap", "currency")),
            (("--key-field", "account", "--key-field", "ref", "--date-field", "ref"),
             ("overlap", "ref")),
            (("--tolerance-cents", "-1"), ("tolerance", "nonnegative")),
            (("--tolerance-cents", "1.5"), ("tolerance", "1.5")),
            (("--tolerance-cents", "abc"), ("tolerance", "abc")),
        ):
            with self.subTest(options=options):
                paths = self.ledgers()
                self.assert_failure((*paths, *options), 2, *details)

    def test_input_errors(self):
        for side, bad, details in (
            ("right", HEADER + b"A,1,USD\nSYNTHETIC-ROW-MARKER,\xff,USD\n",
             ("invalid UTF-8", "byte offset 52")),
            ("right", HEADER + b'"SYNTHETIC-ROW-MARKER,1,USD\n', ("unexpected end of data",)),
            ("left", HEADER + b"SYNTHETIC-ROW-MARKER,1\n", ("L1", "expected 3 fields")),
            ("right", b"txn_id,currency\nSYNTHETIC-ROW-MARKER,USD\n", ("missing", "amount")),
            ("left", b"amount,txn_id,currency,amount\n", ("duplicate", "amount", "1, 4")),
        ):
            with self.subTest(side=side, details=details):
                paths = self.ledgers(bad, RIGHT) if side == "left" else self.ledgers(LEFT, bad)
                affected = paths[0] if side == "left" else paths[1]
                self.assert_failure(paths, 3, side, affected, *details)

    def test_missing_declared_column(self):
        left = b"txn_id,amount,currency,posted_on,\nA,1,USD,2026-04-30,2026-05-01\n"
        for name in ("posted_on", ""):
            with self.subTest(name=name):
                paths = self.ledgers(left, RIGHT)
                self.assert_failure((*paths, "--date-field", name), 3, "right", paths[1],
                                    "missing", repr(name))

    def test_input_io_errors(self):
        left, right, output = self.ledgers()
        absent = self.parent / "absent.csv"
        self.assert_failure((left, absent, output), 3, "right", absent)
        self.assert_failure((self.parent, right, output), 3, "left", self.parent)

    def test_representation_and_legacy_rejections(self):
        # Only v4 writes this unused source header. A silent legacy retry could publish.
        paths = self.ledgers(b"txn_id,amount,currency,SYNTHETIC-ROW-MARKER_x0041_\n", RIGHT)
        self.assert_failure(paths, 4, paths[2], "Source rows", "OOXML escape")
        dated = b"txn_id,amount,currency,posted\nA,1,USD,2026-04-30\n"
        paths = self.ledgers(dated, dated)
        self.assert_failure((*paths, "--date-field", "posted", "--profile", "legacy"),
                            4, paths[2], "date comparisons")

    def test_occupied_and_missing_parent_destinations(self):
        left, right, output = self.ledgers()
        output.mkdir()
        (output / MANIFEST).write_bytes(b"existing manifest")
        (output / WORKBOOK).write_bytes(b"existing workbook")
        (self.parent / ".keep").write_bytes(b"existing sibling")
        for destination in (output, left, self.parent / "absent" / "report"):
            with self.subTest(destination=destination):
                self.assert_failure((left, right, destination), 4, destination)
