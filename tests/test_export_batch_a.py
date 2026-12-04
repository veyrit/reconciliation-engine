import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from reconciliation import reconcile_csv
from reconciliation.export import write_export
from tests import test_export_composite as composite
from tests import test_export_missing_amount as scalar
from tests.test_example4 import MISSING_REF
from tests.test_export import HEADER
from tests.test_slice_a import (
    COMPOSITE_KEY, EQUAL, EXAMPLE8_LEFT, EXAMPLE8_RIGHT, NO_LEFT, NO_RIGHT,
)


MISSING_ID = "Quarantine, missing txn_id"


class BatchAExportTests(unittest.TestCase):
    assert_scalar_export = scalar.MissingAmountExportTests.assert_export
    assert_composite_export = composite.CompositeExportTests.assert_export
    assert_rejected = scalar.MissingAmountExportTests.assert_rejected

    def prepare_inputs(self, left, right):
        # Subcases get independent export names even if an unexpected write succeeds.
        self.parent = Path(self.enterContext(TemporaryDirectory()))
        self.left = self.parent / "left.csv"
        self.right = self.parent / "right.csv"
        self.destination = self.parent / "export"
        self.left.write_bytes(left)
        self.right.write_bytes(right)

    def assert_files(self, left, right, *outputs):
        self.assertEqual(set(self.parent.iterdir()), {self.left, self.right, *outputs})
        self.assertEqual(self.left.read_bytes(), left)
        self.assertEqual(self.right.read_bytes(), right)

    def check_export(self, left, right, totals, outcomes, sources, *, key_fields=("txn_id",)):
        self.prepare_inputs(left, right)
        result = reconcile_csv(self.left, self.right, key_fields=key_fields)
        write_export(result, self.destination)
        if key_fields == COMPOSITE_KEY:
            self.assert_composite_export(left, right, totals, outcomes, sources)
        else:
            self.assert_scalar_export(left, right, outcomes, sources, totals=totals)
        self.assert_files(left, right, self.destination)
        return result

    def test_example6_a(self):
        self.check_export(
            HEADER + b"INV-7,10.00,USD\n", HEADER + b"INV-7 ,10.00,USD\n",
            (1000, 1000, 0),
            [("INV-7", NO_RIGHT, "L1", None, None, 1000),
             ("INV-7 ", NO_LEFT, None, "R1", None, -1000)],
            [("left", "L1", "INV-7", "10.00", "USD"),
             ("right", "R1", "INV-7 ", "10.00", "USD")],
        )

    def test_example6_b(self):
        self.check_export(
            HEADER + b"INV-7,10.00,USD\nINV-7 ,10.00,USD\n", HEADER + b"INV-7,10.00,USD\n",
            (2000, 1000, 1000),
            [("INV-7", EQUAL, "L1", "R1", 0, 0),
             ("INV-7 ", NO_RIGHT, "L2", None, None, 1000)],
            [("left", "L1", "INV-7", "10.00", "USD"),
             ("left", "L2", "INV-7 ", "10.00", "USD"),
             ("right", "R1", "INV-7", "10.00", "USD")],
        )

    def test_example7_a(self):
        data = composite.HEADER + b"OPER,  ,10.00,USD\n"
        self.check_export(
            data, data, (1000, 1000, 0),
            [("OPER", "  ", MISSING_REF, "L1", None, None, 1000),
             ("OPER", "  ", MISSING_REF, None, "R1", None, -1000)],
            [("left", "L1", "OPER", "  ", "10.00", "USD"),
             ("right", "R1", "OPER", "  ", "10.00", "USD")],
            key_fields=COMPOSITE_KEY,
        )

    def test_example7_b(self):
        self.check_export(
            composite.HEADER + b"OPER, INV-7 ,4.00,USD\nOPER,INV-7,6.00,USD\n",
            composite.HEADER + b"OPER,INV-7,6.00,USD\nOPER, INV-7 ,4.00,USD\n",
            (1000, 1000, 0),
            [("OPER", " INV-7 ", EQUAL, "L1", "R2", 0, 0),
             ("OPER", "INV-7", EQUAL, "L2", "R1", 0, 0)],
            [("left", "L1", "OPER", " INV-7 ", "4.00", "USD"),
             ("left", "L2", "OPER", "INV-7", "6.00", "USD"),
             ("right", "R1", "OPER", "INV-7", "6.00", "USD"),
             ("right", "R2", "OPER", " INV-7 ", "4.00", "USD")],
            key_fields=COMPOSITE_KEY,
        )

    def test_priced_scalar_quarantines_preserve_every_occurrence(self):
        result = self.check_export(
            HEADER + b",001.25,USD\n,001.25,USD\n   ,-0.25,USD\nOK,4.00,USD\n",
            HEADER + b"   ,-00.50,USD\nOK,4,USD\n,0,USD\n   ,-00.50,USD\nONLY,0.5,USD\n",
            (625, 350, 275),
            [(None, MISSING_ID, "L1", None, None, 125),
             (None, MISSING_ID, "L2", None, None, 125),
             ("   ", MISSING_ID, "L3", None, None, -25),
             ("   ", MISSING_ID, None, "R1", None, 50),
             (None, MISSING_ID, None, "R3", None, 0),
             ("   ", MISSING_ID, None, "R4", None, 50),
             ("OK", EQUAL, "L4", "R2", 0, 0),
             ("ONLY", NO_LEFT, None, "R5", None, -50)],
            [("left", "L1", None, "001.25", "USD"),
             ("left", "L2", None, "001.25", "USD"),
             ("left", "L3", "   ", "-0.25", "USD"),
             ("left", "L4", "OK", "4.00", "USD"),
             ("right", "R1", "   ", "-00.50", "USD"),
             ("right", "R2", "OK", "4", "USD"),
             ("right", "R3", None, "0", "USD"),
             ("right", "R4", "   ", "-00.50", "USD"),
             ("right", "R5", "ONLY", "0.5", "USD")],
        )
        self.assertEqual((result.left_coverage, result.right_coverage), ((4, 4), (5, 5)))
        for outcome in result.outcomes:
            if outcome.disposition == MISSING_ID:
                self.assertIsNone(outcome.amount_status)

    def test_incomplete_scalar_on_right_only(self):
        self.check_export(
            HEADER + b"A,1.00,USD\n", HEADER + b"   ,-0.40,USD\nA,1,USD\n",
            (100, 60, 40),
            [("A", EQUAL, "L1", "R2", 0, 0), ("   ", MISSING_ID, None, "R1", None, 40)],
            [("left", "L1", "A", "1.00", "USD"), ("right", "R1", "   ", "-0.40", "USD"),
             ("right", "R2", "A", "1", "USD")],
        )

    def test_priced_quarantines_alongside_a_linked_missing_amount(self):
        left = HEADER + b"A,,USD\n,1,USD\n,1,USD\n"
        right = HEADER + b"A,0,USD\n"
        self.prepare_inputs(left, right)
        write_export(reconcile_csv(self.left, self.right), self.destination)
        self.assert_scalar_export(left, right, [
            ("A", "Linked exception, missing left amount", "L1", "R1", None, None),
            (None, MISSING_ID, "L2", None, None, 100),
            (None, MISSING_ID, "L3", None, None, 100),
        ], [
            ("left", "L1", "A", None, "USD"), ("right", "R1", "A", "0", "USD"),
            ("left", "L2", None, "1", "USD"), ("left", "L3", None, "1", "USD"),
        ], totals=(None, 0, None), partial=(200, 0, 2, 1), missing=[("left", "L1")])
        self.assert_files(left, right, self.destination)

    def test_linked_missing_amount_still_requires_a_unique_complete_key(self):
        left = HEADER + b"A,,USD\nB,1,USD\n"
        right = HEADER + b"A,0,USD\nB,1,USD\n"
        self.prepare_inputs(left, right)
        result = reconcile_csv(self.left, self.right)
        pairs = {outcome.txn_id: outcome for outcome in result.outcomes}
        priced = pairs["B"]
        # Give the priced pair the same ID while retaining distinct source references.
        duplicate = replace(
            priced, txn_id="A",
            left=replace(priced.left, fields={**priced.left.fields, "txn_id": "A"}),
            right=replace(priced.right, fields={**priced.right.fields, "txn_id": "A"}),
        )
        self.assert_rejected(replace(result, outcomes=(pairs["A"], duplicate)))
        self.assert_files(left, right)

    def test_incomplete_scalar_cannot_form_a_pair(self):
        data = HEADER + b",1.00,USD\n"
        self.prepare_inputs(data, data)
        result = reconcile_csv(self.left, self.right)
        left = next(item for item in result.outcomes if item.left is not None)
        right = next(item.right for item in result.outcomes if item.right is not None)
        pair = replace(left, right=right, pair_difference_cents=0)
        for false_link in (pair, replace(pair, disposition=EQUAL, amount_status="equal",
                                         contribution_cents=0)):
            with self.subTest(disposition=false_link.disposition):
                self.assert_rejected(replace(result, outcomes=(false_link,)))
        self.assert_files(data, data)

    def test_complete_scalar_cannot_claim_a_missing_id(self):
        left = HEADER + b" A ,1,USD\n"
        self.prepare_inputs(left, HEADER)
        result = reconcile_csv(self.left, self.right)
        outcome, = result.outcomes
        self.assert_rejected(replace(result, outcomes=(replace(outcome, disposition=MISSING_ID),)))
        self.assert_files(left, HEADER)

    def test_inconsistent_scalar_quarantines(self):
        for side, left, right in (
            ("left", HEADER + b",1.25,USD\n", HEADER),
            ("right", HEADER, HEADER + b"   ,-1.25,USD\n"),
        ):
            self.prepare_inputs(left, right)
            result = reconcile_csv(self.left, self.right)
            outcome, = result.outcomes
            row = getattr(outcome, side)
            changed_key = replace(row, fields={**row.fields, "txn_id": " "})
            changed_amount = replace(row, fields={**row.fields, "amount": "1.26"})
            for changes in (
                {"txn_id": "complete"}, {side: changed_key}, {side: changed_amount},
                {side: replace(row, amount_cents=None)}, {"disposition": MISSING_REF},
                {"disposition": NO_RIGHT}, {"pair_difference_cents": 0}, {"amount_status": "equal"},
                {"contribution_cents": -outcome.contribution_cents}, {"contribution_cents": 124},
            ):
                with self.subTest(side=side, changes=changes):
                    self.assert_rejected(replace(result, outcomes=(replace(outcome, **changes),)))
            self.assert_files(left, right)

    def test_scalar_quarantines_require_exact_reference_coverage(self):
        right = HEADER + b",1,USD\n,1,USD\n"
        self.prepare_inputs(HEADER, right)
        result = reconcile_csv(self.left, self.right)
        first, second = result.outcomes
        repeated_ref = replace(second, right=replace(second.right, ref=first.right.ref))
        for name, changes in (
            ("repeated reference", {"outcomes": (first, repeated_ref)}),
            ("omitted row", {"outcomes": (first,)}),
            ("inflated row count", {"right_coverage": (3, 3)}),
            ("understated usable count", {"right_coverage": (1, 2)}),
        ):
            with self.subTest(name=name):
                self.assert_rejected(replace(result, **changes))
        self.assert_files(HEADER, right)

    def test_example8_stops_at_the_invalid_file_byte(self):
        self.prepare_inputs(EXAMPLE8_LEFT, EXAMPLE8_RIGHT)
        self.assertEqual((len(EXAMPLE8_LEFT), len(EXAMPLE8_RIGHT)), (56, 56))
        self.assertEqual(EXAMPLE8_RIGHT.index(b"\xff"), 45)
        with self.assertRaises(ValueError) as error:
            reconcile_csv(self.left, self.right)
        self.assertEqual(str(error.exception),
                         f"right input {self.right}: invalid UTF-8 at byte offset 45")
        self.assert_files(EXAMPLE8_LEFT, EXAMPLE8_RIGHT)

    def test_ooxml_escape_tokens_in_scalar_and_composite_keys(self):
        for fields, key in (
            (("txn_id",), b"_x0041_"), (("txn_id",), b"prefix_xaB9F_suffix"),
            (("txn_id",), b"_x005F_"), (COMPOSITE_KEY, b"acct_x000D__x000D_tail,R"),
            (COMPOSITE_KEY, b"A,before_x005F__x00aF_after"),
        ):
            with self.subTest(fields=fields, key=key):
                header = composite.HEADER if fields == COMPOSITE_KEY else HEADER
                right = header + key + b",1,USD\n"
                self.prepare_inputs(header, right)
                result = reconcile_csv(self.left, self.right, key_fields=fields)
                with self.assertRaisesRegex(ValueError, "OOXML escape"):
                    write_export(result, self.destination)
                self.assert_files(header, right)

    def test_ooxml_escape_in_nonkey_text(self):
        left = HEADER + b"A,1,USD\n"
        self.prepare_inputs(left, HEADER)
        result = reconcile_csv(self.left, self.right)
        outcome, = result.outcomes
        altered = replace(outcome, disposition="Review _x00aF_")
        with self.assertRaisesRegex(ValueError, "OOXML escape"):
            write_export(replace(result, outcomes=(altered,)), self.destination)
        self.assert_files(left, HEADER)

    def test_literal_ooxml_near_misses(self):
        account = "_X0041_|_x12A_|_x00001_"
        ref = "_xabG9_|x0041_|_x0041!"
        left = composite.HEADER + f"{account},{ref},001.0,USD\n".encode()
        right = composite.HEADER + f"{account},{ref},1.00,USD\n".encode()
        self.check_export(
            left, right, (100, 100, 0), [(account, ref, EQUAL, "L1", "R1", 0, 0)],
            [("left", "L1", account, ref, "001.0", "USD"),
             ("right", "R1", account, ref, "1.00", "USD")], key_fields=COMPOSITE_KEY,
        )

    def test_ooxml_escape_cleanup_and_retry_at_the_same_destination(self):
        left = HEADER + b"_x005F_x0041_,001,USD\n"
        self.prepare_inputs(left, HEADER)
        rejected = reconcile_csv(self.left, self.right)
        with self.assertRaisesRegex(ValueError, "OOXML escape"):
            write_export(rejected, self.destination)
        self.assert_files(left, HEADER)

        corrected = HEADER + b"_x005G_,001,USD\n"
        self.left.write_bytes(corrected)
        write_export(reconcile_csv(self.left, self.right), self.destination)
        self.assert_scalar_export(corrected, HEADER, [
            ("_x005G_", NO_RIGHT, "L1", None, None, 100),
        ], [("left", "L1", "_x005G_", "001", "USD")], totals=(100, 0, 100))
        published = {p.name: p.read_bytes() for p in self.destination.iterdir()}
        with self.assertRaises(FileExistsError):
            write_export(rejected, self.destination)
        self.assertEqual({p.name: p.read_bytes() for p in self.destination.iterdir()}, published)
        self.assert_files(corrected, HEADER, self.destination)
