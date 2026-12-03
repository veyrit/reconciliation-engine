"""Compare validated USD rows by exact transaction ID."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class SourceRow:
    """Original decoded fields and a side-local reference, numbered from the first data record."""

    ref: str
    fields: Mapping[str, str]
    amount_cents: int


@dataclass(frozen=True)
class Outcome:
    txn_id: str
    left: SourceRow | None
    right: SourceRow | None
    disposition: str
    pair_difference_cents: int | None
    contribution_cents: int


@dataclass(frozen=True)
class Reconciliation:
    outcomes: tuple[Outcome, ...]
    left_total_cents: int
    right_total_cents: int
    tolerance_cents: int = 0

    @property
    def ledger_difference_cents(self) -> int:
        return self.left_total_cents - self.right_total_cents


def _index_unique(rows: Iterable[SourceRow]) -> dict[str, SourceRow]:
    by_id = {}
    for row in rows:
        txn_id = row.fields["txn_id"]
        if txn_id in by_id:
            raise ValueError(f"duplicate txn_id {txn_id!r} in {by_id[txn_id].ref} and {row.ref}")
        by_id[txn_id] = row
    return by_id


def compare_rows(
    left_rows: Iterable[SourceRow], right_rows: Iterable[SourceRow]
) -> Reconciliation:
    left = _index_unique(left_rows)
    right = _index_unique(right_rows)
    outcomes = []
    for txn_id in sorted(left.keys() | right.keys()):
        left_row = left.get(txn_id)
        right_row = right.get(txn_id)
        pair_difference = None
        if left_row is None:
            disposition = "Quarantine, missing left counterpart"
            contribution = -right[txn_id].amount_cents
        elif right_row is None:
            disposition = "Quarantine, missing right counterpart"
            contribution = left_row.amount_cents
        else:
            pair_difference = left_row.amount_cents - right_row.amount_cents
            disposition = (
                "Paired, equal amounts" if pair_difference == 0 else "Paired, changed amount"
            )
            contribution = pair_difference
        outcomes.append(Outcome(
            txn_id=txn_id,
            left=left_row,
            right=right_row,
            disposition=disposition,
            pair_difference_cents=pair_difference,
            contribution_cents=contribution,
        ))

    return Reconciliation(
        outcomes=tuple(outcomes),
        left_total_cents=sum(row.amount_cents for row in left.values()),
        right_total_cents=sum(row.amount_cents for row in right.values()),
    )
