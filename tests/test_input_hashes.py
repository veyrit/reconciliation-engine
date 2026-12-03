import hashlib
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from reconciliation import reconcile_csv
from reconciliation.core import compare_rows


class InputHashTests(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.left = directory / "left.csv"
        self.right = directory / "right.csv"

    def assert_input_hashes(self, result, left_bytes, right_bytes):
        self.assertEqual(result.left_input_sha256, hashlib.sha256(left_bytes).hexdigest())
        self.assertEqual(result.right_input_sha256, hashlib.sha256(right_bytes).hexdigest())

    def test_equivalent_csv_bytes_and_swapped_inputs(self):
        plain = b"txn_id,amount,currency,memo\nA,012.50,USD,caf\xc3\xa9\n"
        fields = {"txn_id": "A", "amount": "012.50", "currency": "USD", "memo": "café"}
        self.left.write_bytes(plain)
        variants = {
            "CRLF": plain.replace(b"\n", b"\r\n"),
            "CR": plain.replace(b"\n", b"\r"),
            "quoted amount": plain.replace(b"012.50", b'"012.50"'),
            "unterminated UTF-8 line": plain.removesuffix(b"\n"),
        }
        for spelling, variant in variants.items():
            self.right.write_bytes(variant)
            for left, right, left_bytes, right_bytes in (
                (self.left, self.right, plain, variant),
                (self.right, self.left, variant, plain),
            ):
                with self.subTest(spelling=spelling, left=left.name):
                    result = reconcile_csv(left, right)
                    self.assert_input_hashes(result, left_bytes, right_bytes)
                    pair, = result.outcomes
                    self.assertEqual(pair.disposition, "Paired, equal amounts")
                    self.assertEqual((pair.pair_difference_cents, pair.contribution_cents), (0, 0))
                    for row, ref in ((pair.left, "L1"), (pair.right, "R1")):
                        self.assertEqual(
                            (row.ref, row.fields, row.amount_cents), (ref, fields, 1250)
                        )
                    self.assertEqual(
                        (result.left_coverage, result.right_coverage), ((1, 1), (1, 1))
                    )
                    self.assertEqual(
                        (result.left_total_cents, result.right_total_cents), (1250, 1250)
                    )
                    self.assertEqual(left.read_bytes(), left_bytes)
                    self.assertEqual(right.read_bytes(), right_bytes)

    def test_header_only_files_and_decoded_rows(self):
        left_bytes = b"txn_id,amount,currency\n"
        right_bytes = b"currency,amount,txn_id"
        self.left.write_bytes(left_bytes)
        self.right.write_bytes(right_bytes)
        result = reconcile_csv(self.left, self.right)
        self.assertEqual(result.outcomes, ())
        self.assert_input_hashes(result, left_bytes, right_bytes)

        rows_only = compare_rows([], [])
        self.assertIsNone(rows_only.left_input_sha256)
        self.assertIsNone(rows_only.right_input_sha256)

    def test_hashes_follow_open_files_when_paths_are_replaced(self):
        header = b"txn_id,amount,currency\n"
        left_bytes = header + b"A,12.50,USD\n"
        right_bytes = header + b"A,12.25,USD\n"
        replacement = header + b"B,99.00,USD\n"
        for path, original in ((self.left, left_bytes), (self.right, right_bytes)):
            path.write_bytes(original)
            path.with_suffix(".next").write_bytes(replacement)

        real_open = open
        opened = set()

        def open_and_replace(file, *args, **kwargs):
            path = Path(file)
            if path not in (self.left, self.right):
                return real_open(file, *args, **kwargs)
            self.assertNotIn(path, opened, f"reopened {path}")
            opened.add(path)
            stream = real_open(file, *args, **kwargs)
            # The descriptor still sees the original. The pathname now names different bytes.
            path.with_suffix(".next").replace(path)
            stream.seek = Mock(side_effect=AssertionError(f"rewound {path}"))
            return stream

        with patch("io.open", open_and_replace), patch("builtins.open", open_and_replace):
            result = reconcile_csv(self.left, self.right)

        self.assert_input_hashes(result, left_bytes, right_bytes)
        pair, = result.outcomes
        self.assertEqual((pair.txn_id, pair.disposition), ("A", "Paired, changed amount"))
        self.assertEqual((pair.pair_difference_cents, result.ledger_difference_cents), (25, 25))
        self.assertEqual(self.left.read_bytes(), replacement)
        self.assertEqual(self.right.read_bytes(), replacement)

    def test_invalid_utf8_at_eof_stops_before_matching(self):
        valid = b"txn_id,amount,currency\ncaf\xc3\xa9,1.25,USD\n"
        damaged = valid + b"B,0,US\xc3"
        self.left.write_bytes(valid)
        self.right.write_bytes(damaged)
        with patch("reconciliation.compare_rows") as matcher:
            with self.assertRaises(ValueError) as error:
                reconcile_csv(self.left, self.right)
        matcher.assert_not_called()
        expected = f"right input {self.right}: invalid UTF-8 at byte offset {len(damaged) - 1}"
        self.assertEqual(str(error.exception), expected)
        self.assertEqual(self.left.read_bytes(), valid)
        self.assertEqual(self.right.read_bytes(), damaged)
