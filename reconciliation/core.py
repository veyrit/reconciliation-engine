"""Compare validated USD rows by exact key fields."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass


TXN_ID_FIELDS = ("txn_id",)


@dataclass(frozen=True)
class SourceRow:
    """Original decoded fields and a side-local reference, numbered from the first data record."""

    ref: str
    fields: Mapping[str, str]
    amount_cents: int


@dataclass(frozen=True)
class Outcome:
    txn_id: str | tuple[str, ...]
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


def _group_rows(
    rows: Iterable[SourceRow], key_fields: tuple[str, ...]
) -> dict[tuple[str, ...], list[SourceRow]]:
    groups: dict[tuple[str, ...], list[SourceRow]] = {}
    for row in rows:
        key = tuple(row.fields[name] for name in key_fields)
        group = groups.setdefault(key, [])
        if group and key_fields == TXN_ID_FIELDS:
            raise ValueError(f"duplicate txn_id {key[0]!r} in {group[0].ref} and {row.ref}")
        group.append(row)
    return groups


def _quarantine_disposition(left_count: int, right_count: int) -> str:
    if left_count > 1 and right_count > 1:
        repeated = "both sides"
    elif left_count > 1:
        repeated = "left"
    elif right_count > 1:
        repeated = "right"
    else:
        missing = "right" if left_count else "left"
        return f"Quarantine, missing {missing} counterpart"
    return f"Quarantine, duplicate key on {repeated} ({left_count} left, {right_count} right)"


def compare_rows(
    left_rows: Iterable[SourceRow],
    right_rows: Iterable[SourceRow],
    key_fields: tuple[str, ...] = TXN_ID_FIELDS,
) -> Reconciliation:
    left = _group_rows(left_rows, key_fields)
    right = _group_rows(right_rows, key_fields)
    outcomes = []
    for key in sorted(left.keys() | right.keys()):
        left_group = left.get(key, ())
        right_group = right.get(key, ())
        left_count, right_count = len(left_group), len(right_group)
        txn_id = key[0] if key_fields == TXN_ID_FIELDS else key
        if left_count == 1 and right_count == 1:
            left_row, right_row = left_group[0], right_group[0]
            pair_difference = left_row.amount_cents - right_row.amount_cents
            disposition = (
                "Paired, equal amounts" if pair_difference == 0 else "Paired, changed amount"
            )
            outcomes.append(Outcome(
                txn_id, left_row, right_row, disposition,
                pair_difference_cents=pair_difference, contribution_cents=pair_difference,
            ))
            continue

        disposition = _quarantine_disposition(left_count, right_count)
        for row in left_group:
            outcomes.append(Outcome(
                txn_id, row, None, disposition,
                pair_difference_cents=None, contribution_cents=row.amount_cents,
            ))
        for row in right_group:
            outcomes.append(Outcome(
                txn_id, None, row, disposition,
                pair_difference_cents=None, contribution_cents=-row.amount_cents,
            ))

    return Reconciliation(
        outcomes=tuple(outcomes),
        left_total_cents=sum(row.amount_cents for group in left.values() for row in group),
        right_total_cents=sum(row.amount_cents for group in right.values() for row in group),
    )
