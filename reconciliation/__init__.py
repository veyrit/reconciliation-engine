"""Local USD reconciliation."""

from pathlib import Path

from .core import ACCOUNT_REF_FIELDS, TXN_ID_FIELDS, Reconciliation, compare_rows
from .csv_input import read_ledger


__all__ = ["reconcile_csv"]


def reconcile_csv(
    left_path: str | Path,
    right_path: str | Path,
    *,
    key_fields: tuple[str, ...] = TXN_ID_FIELDS,
) -> Reconciliation:
    """Compare two UTF-8 CSV ledgers at zero tolerance.

    A zero-length amount requires a unique match with a usable USD counterpart.
    Both rows stay linked and their difference is unknown. Currency must be USD.
    Keys use the original decoded text. An empty or all-ASCII-space component
    quarantines its row individually when the amount is usable. The default
    Outcome.txn_id is a string and complete IDs must be unique within each ledger.
    With key_fields=("account", "ref"), Outcome.txn_id holds the ordered tuple.
    A duplicate complete tuple on either side quarantines every row with that key.
    Unreadable or unsupported inputs raise ValueError before a result is returned.
    A UTF-8 decoding error identifies the side, path and zero-based file byte offset.
    """
    if key_fields not in (TXN_ID_FIELDS, ACCOUNT_REF_FIELDS):
        raise ValueError(f"unsupported key_fields: {key_fields!r}")
    left = read_ledger(left_path, "left", key_fields)
    right = read_ledger(right_path, "right", key_fields)
    return compare_rows(left, right, key_fields)
