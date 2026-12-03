import unittest
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from reconciliation import reconcile_csv
from tests.test_example1 import read_records


ID_HEADER = "txn_id,amount,currency\n"
COMPOSITE_HEADER = "account,ref,amount,currency\n"
COMPOSITE_KEY = ("account", "ref")
EQUAL = "Paired, equal amounts"
CHANGED = "Paired, changed amount"
NO_LEFT = "Quarantine, missing left counterpart"
NO_RIGHT = "Quarantine, missing right counterpart"

EXAMPLE8_LEFT = b'txn_id,amount,currency\nTX-801,10.00,USD\nTX-802,5.00,USD\n'
EXAMPLE8_RIGHT = b'txn_id,amount,currency\nTX-801,10.00,USD\nTX-80\xff,5.00,USD\n'


class SliceATests(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.left = directory / "left.csv"
        self.right = directory / "right.csv"

    def assert_case(self, left_csv, right_csv, expected_outcomes, totals, **options):
        self.left.write_text(left_csv, encoding="utf-8", newline="")
        self.right.write_text(right_csv, encoding="utf-8", newline="")
        left_records = read_records(self.left)
        right_records = read_records(self.right)
        result = reconcile_csv(self.left, self.right, **options)

        actual_outcomes = [
            (
                item.txn_id,
                item.left.ref if item.left else None,
                item.right.ref if item.right else None,
                item.disposition,
                item.pair_difference_cents,
                item.contribution_cents,
            )
            for item in result.outcomes
        ]
        self.assertCountEqual(actual_outcomes, expected_outcomes)
        for prefix, records, rows, coverage in (
            ("L", left_records, [item.left for item in result.outcomes], result.left_coverage),
            ("R", right_records, [item.right for item in result.outcomes], result.right_coverage),
        ):
            self.assertCountEqual(
                [(row.ref, row.fields, row.amount_cents) for row in rows if row is not None],
                [(f"{prefix}{i}", fields, int(Decimal(fields["amount"]) * 100))
                 for i, fields in enumerate(records, 1)],
            )
            self.assertEqual(coverage, (len(records), len(records)))
        subtotals = result.left_known_subtotal_cents, result.right_known_subtotal_cents
        self.assertEqual(subtotals, totals)
        self.assertEqual((result.left_total_cents, result.right_total_cents), totals)
        difference = totals[0] - totals[1]
        self.assertEqual(result.ledger_difference_cents, difference)
        self.assertEqual(sum(item.contribution_cents for item in result.outcomes), difference)

    def test_example6_a(self):
        self.assert_case(
            ID_HEADER + "INV-7,10.00,USD\n",
            ID_HEADER + "INV-7 ,10.00,USD\n",
            [("INV-7", "L1", None, NO_RIGHT, None, 1000),
             ("INV-7 ", None, "R1", NO_LEFT, None, -1000)],
            (1000, 1000),
        )

    def test_example6_b(self):
        self.assert_case(
            ID_HEADER + "INV-7,10.00,USD\nINV-7 ,10.00,USD\n",
            ID_HEADER + "INV-7,10.00,USD\n",
            [("INV-7", "L1", "R1", EQUAL, 0, 0),
             ("INV-7 ", "L2", None, NO_RIGHT, None, 1000)],
            (2000, 1000),
        )

    def test_example7_a(self):
        ledger = COMPOSITE_HEADER + "OPER,  ,10.00,USD\n"
        missing = "Quarantine, missing ref"
        self.assert_case(
            ledger, ledger,
            [(("OPER", "  "), "L1", None, missing, None, 1000),
             (("OPER", "  "), None, "R1", missing, None, -1000)],
            (1000, 1000), key_fields=COMPOSITE_KEY,
        )

    def test_example7_b(self):
        self.assert_case(
            COMPOSITE_HEADER + "OPER, INV-7 ,4.00,USD\nOPER,INV-7,6.00,USD\n",
            COMPOSITE_HEADER + "OPER,INV-7,6.00,USD\nOPER, INV-7 ,4.00,USD\n",
            [(("OPER", " INV-7 "), "L1", "R2", EQUAL, 0, 0),
             (("OPER", "INV-7"), "L2", "R1", EQUAL, 0, 0)],
            (1000, 1000), key_fields=COMPOSITE_KEY,
        )

    def test_repeated_missing_ids(self):
        missing = "Quarantine, missing txn_id"
        repeated = "  ,-0.25,USD\n" * 2
        self.assert_case(
            ID_HEADER + ",2.00,USD\n" * 2 + repeated,
            ID_HEADER + repeated + ",001.25,USD\n" * 2,
            [("", "L1", None, missing, None, 200),
             ("", "L2", None, missing, None, 200),
             ("  ", "L3", None, missing, None, -25),
             ("  ", "L4", None, missing, None, -25),
             ("  ", None, "R1", missing, None, 25),
             ("  ", None, "R2", missing, None, 25),
             ("", None, "R3", missing, None, -125),
             ("", None, "R4", missing, None, -125)],
            (350, 200),
        )

    def test_repeated_missing_composite_components(self):
        missing = "Quarantine, missing account and ref"
        repeated = COMPOSITE_HEADER + " ,  ,-0.75,USD\n" * 2
        self.assert_case(
            repeated + " ,R,1.25,USD\n", repeated,
            [((" ", "  "), "L1", None, missing, None, -75),
             ((" ", "  "), "L2", None, missing, None, -75),
             ((" ", "R"), "L3", None, "Quarantine, missing account", None, 125),
             ((" ", "  "), None, "R1", missing, None, 75),
             ((" ", "  "), None, "R2", missing, None, 75)],
            (-25, -150), key_fields=COMPOSITE_KEY,
        )

    def test_tab_unicode_spaces_and_leading_space_ids(self):
        self.assert_case(
            ID_HEADER + "\t,1.00,USD\n\u00a0,2.00,USD\n A,3.00,USD\nA,4.00,USD\n\u2003,0.50,USD\n",
            ID_HEADER + "A,4.00,USD\n\u00a0,2.25,USD\n\t,1.00,USD\n\u2003,0.50,USD\n",
            [("\t", "L1", "R3", EQUAL, 0, 0),
             ("\u00a0", "L2", "R2", CHANGED, -25, -25),
             (" A", "L3", None, NO_RIGHT, None, 300),
             ("A", "L4", "R1", EQUAL, 0, 0),
             ("\u2003", "L5", "R4", EQUAL, 0, 0)],
            (1050, 775),
        )

    def test_whitespace_in_complete_composite_groups(self):
        duplicate = "Quarantine, duplicate key on left (2 left, 1 right)"
        self.assert_case(
            COMPOSITE_HEADER + " OPER,\t,1.00,USD\n OPER,\t,2.00,USD\n"
            "OPER,\t,3.00,USD\nOPER,\u00a0,4.00,USD\n",
            COMPOSITE_HEADER + "OPER,\u00a0,4.00,USD\n OPER,\t,-0.50,USD\n"
            "OPER,\t,3.00,USD\nOPER ,\t,0.75,USD\n",
            [((" OPER", "\t"), "L1", None, duplicate, None, 100),
             ((" OPER", "\t"), "L2", None, duplicate, None, 200),
             ((" OPER", "\t"), None, "R2", duplicate, None, 50),
             (("OPER", "\t"), "L3", "R3", EQUAL, 0, 0),
             (("OPER", "\u00a0"), "L4", "R1", EQUAL, 0, 0),
             (("OPER ", "\t"), None, "R4", NO_LEFT, None, -75)],
            (1000, 725), key_fields=COMPOSITE_KEY,
        )

    def test_repeated_complete_padded_id_is_rejected(self):
        self.left.write_text(ID_HEADER + "A,1.00,USD\n", encoding="utf-8")
        self.right.write_text(ID_HEADER + " A ,1.00,USD\n" * 2, encoding="utf-8")
        for left, right, prefix in ((self.left, self.right, "R"), (self.right, self.left, "L")):
            with self.subTest(prefix=prefix):
                message = f"duplicate txn_id ' A ' in {prefix}1 and {prefix}2"
                with self.assertRaisesRegex(ValueError, message):
                    reconcile_csv(left, right)

    def assert_decode_error(self, left, right, side, offset):
        path = left if side == "left" else right
        with patch("reconciliation.compare_rows") as matcher:
            with self.assertRaises(ValueError) as error:
                reconcile_csv(left, right)
        matcher.assert_not_called()
        diagnostic = f"{side} input {path}: invalid UTF-8 at byte offset {offset}"
        self.assertEqual(str(error.exception), diagnostic)

    def test_example8_exact_bytes(self):
        self.left.write_bytes(EXAMPLE8_LEFT)
        self.right.write_bytes(EXAMPLE8_RIGHT)
        self.assertEqual(len(EXAMPLE8_RIGHT), 56)
        self.assertEqual(EXAMPLE8_RIGHT.index(b"\xff"), 45)
        self.assert_decode_error(self.left, self.right, "right", 45)
        self.assert_decode_error(self.right, self.left, "left", 45)

    def test_example8_late_invalid_sequence(self):
        self.left.write_bytes(EXAMPLE8_LEFT)
        records = "".join(f"café-{i},0.01,USD\r\n" for i in range(1000)).encode("utf-8")
        # Put the lead byte just before a 32 KiB boundary in the original file.
        prefix = (EXAMPLE8_LEFT + records).ljust(32767, b"X")
        for suffix in (b"\xe2\x82!,5.00,USD\n", b"\xe2\x82"):
            with self.subTest(suffix=suffix):
                self.right.write_bytes(prefix + suffix)
                offset = self.right.read_bytes().index(b"\xe2\x82")
                self.assertGreater(offset, 8192)
                self.assert_decode_error(self.left, self.right, "right", offset)
                self.assert_decode_error(self.right, self.left, "left", offset)

    def test_multiline_fields_and_record_terminators(self):
        key = " A\r\nB\rC\nD "
        self.assert_case(
            f'txn_id,amount,currency,memo\r"{key}",-0.25,USD,"one,\rtwo"\r'
            "END,1.50,USD,last\u2028line\r",
            "currency,memo,amount,txn_id\r\nUSD,last\u2028line,1.50,END\r\n"
            f'USD,"one,\rtwo",-0.26,"{key}"\r\n',
            [(key, "L1", "R2", CHANGED, 1, 1), ("END", "L2", "R1", EQUAL, 0, 0)],
            (125, 124),
        )

    def test_malformed_quoting(self):
        self.left.write_bytes(EXAMPLE8_LEFT)
        self.right.write_bytes(b'txn_id,amount,currency\n"TX-801"x,10.00,USD\n')
        with self.assertRaises(ValueError) as error:
            reconcile_csv(self.left, self.right)
        self.assertTrue(str(error.exception).startswith(f"right input {self.right}:"))
