import csv
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from reconciliation import reconcile_csv


FIXTURES = Path(__file__).parent / "fixtures" / "synthetic"
LEFT = FIXTURES / "example1_left.csv"
RIGHT = FIXTURES / "example1_right.csv"


def read_records(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def write_reordered(source, target, headers, order):
    records = read_records(source)
    with target.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=headers, lineterminator="\n")
        writer.writeheader()
        writer.writerows(records[i] for i in order)


def refs_by_key(result):
    return {
        item.txn_id: (
            item.left.ref if item.left is not None else None,
            item.right.ref if item.right is not None else None,
        )
        for item in result.outcomes
    }


def outcomes_by_key(result):
    return {
        item.txn_id: (item.disposition, item.pair_difference_cents, item.contribution_cents)
        for item in result.outcomes
    }


def totals(result):
    return result.left_total_cents, result.right_total_cents, result.ledger_difference_cents


class Example1Tests(unittest.TestCase):
    def test_contract(self):
        result = reconcile_csv(LEFT, RIGHT)
        self.assertEqual(len(result.outcomes), 4)
        self.assertEqual(refs_by_key(result), {
            "TX-101": ("L1", "R3"),
            "TX-102": ("L2", "R2"),
            "TX-103": ("L3", None),
            "TX-104": (None, "R1"),
        })
        self.assertEqual(outcomes_by_key(result), {
            "TX-101": ("Paired, equal amounts", 0, 0),
            "TX-102": ("Paired, changed amount", 63, 63),
            "TX-103": ("Quarantine, missing right counterpart", None, 1605),
            "TX-104": ("Quarantine, missing left counterpart", None, -990),
        })
        left_rows = [item.left for item in result.outcomes if item.left is not None]
        right_rows = [item.right for item in result.outcomes if item.right is not None]
        for prefix, path, rows in (("L", LEFT, left_rows), ("R", RIGHT, right_rows)):
            expected = [
                (f"{prefix}{i}", fields) for i, fields in enumerate(read_records(path), 1)
            ]
            self.assertCountEqual([(row.ref, row.fields) for row in rows], expected)
        self.assertEqual(result.tolerance_cents, 0)
        self.assertEqual(totals(result), (18015, 17337, 678))
        self.assertEqual(sum(item.contribution_cents for item in result.outcomes), 678)

    def test_reordering(self):
        original = reconcile_csv(LEFT, RIGHT)
        moved_refs = {
            "TX-101": ("L3", "R1"),
            "TX-102": ("L1", "R3"),
            "TX-103": ("L2", None),
            "TX-104": (None, "R2"),
        }
        cases = (
            ("columns only", (0, 1, 2), (0, 1, 2), refs_by_key(original)),
            ("columns and rows", (1, 2, 0), (2, 0, 1), moved_refs),
        )
        with TemporaryDirectory() as directory:
            left = Path(directory) / "left.csv"
            right = Path(directory) / "right.csv"
            for name, left_order, right_order, expected_refs in cases:
                with self.subTest(name=name):
                    write_reordered(LEFT, left, ("amount", "txn_id", "currency"), left_order)
                    write_reordered(RIGHT, right, ("txn_id", "amount", "currency"), right_order)
                    reordered = reconcile_csv(left, right)
                    self.assertEqual(len(reordered.outcomes), len(original.outcomes))
                    self.assertEqual(outcomes_by_key(reordered), outcomes_by_key(original))
                    self.assertEqual(totals(reordered), totals(original))
                    self.assertEqual(refs_by_key(reordered), expected_refs)

    def test_cent_change(self):
        original = reconcile_csv(LEFT, RIGHT)
        with TemporaryDirectory() as directory:
            right = Path(directory) / "right.csv"
            source = RIGHT.read_bytes()
            original_record = b"USD,TX-102,38.07"
            self.assertEqual(source.count(original_record), 1)
            right.write_bytes(source.replace(original_record, b"USD,TX-102,38.08", 1))
            modified = reconcile_csv(LEFT, right)

        before = {item.txn_id: item for item in original.outcomes}
        after = {item.txn_id: item for item in modified.outcomes}
        self.assertEqual(len(modified.outcomes), len(original.outcomes))
        before.pop("TX-102")
        changed = after.pop("TX-102")
        self.assertEqual(after, before)
        self.assertEqual(changed.disposition, "Paired, changed amount")
        self.assertEqual(changed.pair_difference_cents, 62)
        self.assertEqual(changed.contribution_cents, 62)
        self.assertEqual(totals(modified), (18015, 17338, 677))
