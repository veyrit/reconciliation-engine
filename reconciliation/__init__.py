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
    tolerance_cents: int = 0,
    date_fields: tuple[str, ...] = (),
) -> Reconciliation:
    """Compare two UTF-8 CSV ledgers using an inclusive nonnegative integer tolerance in cents.

    Only exact USD amounts count toward coverage and totals. Unique pairs keep
    their signed difference whenever both amounts are usable. A row issue keeps
    the pair linked for review. Declared non-key dates use ASCII YYYY-MM-DD.
    Keys use the original decoded text. An empty or all-ASCII-space component
    quarantines its row individually. The default Outcome.txn_id is a string,
    and complete IDs must be unique within each ledger.
    With key_fields=("account", "ref"), Outcome.txn_id holds the ordered tuple.
    A duplicate complete tuple on either side quarantines every row with that key.
    File, header and CSV parsing failures raise ValueError before matching.
    A UTF-8 decoding error identifies the side, path and zero-based file byte offset.
    """
    if key_fields not in (TXN_ID_FIELDS, ACCOUNT_REF_FIELDS):
        raise ValueError(f"unsupported key_fields: {key_fields!r}")
    if (
        not isinstance(tolerance_cents, int)
        or isinstance(tolerance_cents, bool)
        or tolerance_cents < 0
    ):
        raise ValueError("tolerance_cents must be a nonnegative integer")
    left = read_ledger(left_path, "left", key_fields, date_fields)
    right = read_ledger(right_path, "right", key_fields, date_fields)
    return compare_rows(left, right, key_fields, tolerance_cents=tolerance_cents)
