"""Local USD reconciliation."""

from pathlib import Path

from .core import Reconciliation, compare_rows
from .csv_input import read_ledger


__all__ = ["reconcile_csv"]


def reconcile_csv(left_path: str | Path, right_path: str | Path) -> Reconciliation:
    """Compare two UTF-8 CSV ledgers at zero tolerance.

    Each ledger needs unique, nonblank txn_id values and usable USD amounts.
    Unreadable or unsupported inputs raise ValueError before a result is returned.
    """
    left = read_ledger(left_path, "left")
    right = read_ledger(right_path, "right")
    return compare_rows(left, right)
