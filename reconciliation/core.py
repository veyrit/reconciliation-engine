"""Compare validated USD rows by exact key fields."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass


TXN_ID_FIELDS = ("txn_id",)


@dataclass(frozen=True)
class SourceRow:
    """Original decoded fields and a side-local reference, numbered from the first data record."""

    ref: str
    fields: Mapping[str, str]
    amount_cents: int | None


@dataclass(frozen=True)
class Outcome:
    txn_id: str | tuple[str, ...]
    left: SourceRow | None
    right: SourceRow | None
    disposition: str
    pair_difference_cents: int | None
    contribution_cents: int | None


@dataclass(frozen=True)
class Reconciliation:
    """Each ledger's coverage is (usable rows, total rows)."""

    outcomes: tuple[Outcome, ...]
    left_known_subtotal_cents: int
    right_known_subtotal_cents: int
    left_coverage: tuple[int, int]
    right_coverage: tuple[int, int]
    tolerance_cents: int = 0

    @property
    def left_total_cents(self) -> int | None:
        usable, total = self.left_coverage
        return self.left_known_subtotal_cents if usable == total else None

    @property
    def right_total_cents(self) -> int | None:
        usable, total = self.right_coverage
        return self.right_known_subtotal_cents if usable == total else None

    @property
    def ledger_difference_cents(self) -> int | None:
        left, right = self.left_total_cents, self.right_total_cents
        if left is None or right is None:
            return None
        return left - right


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


def _require_amount(row: SourceRow) -> int:
    if row.amount_cents is None:
        raise ValueError(f"{row.ref}: missing amount requires a unique matched pair")
    return row.amount_cents


def _pair_rows(txn_id: str | tuple[str, ...], left: SourceRow, right: SourceRow) -> Outcome:
    if left.amount_cents is None and right.amount_cents is None:
        raise ValueError(f"{left.ref} and {right.ref}: missing amount on both sides")
    if left.amount_cents is None or right.amount_cents is None:
        side = "left" if left.amount_cents is None else "right"
        disposition = f"Linked exception, missing {side} amount"
        difference = None
    else:
        difference = left.amount_cents - right.amount_cents
        disposition = "Paired, equal amounts" if difference == 0 else "Paired, changed amount"
    return Outcome(
        txn_id, left, right, disposition,
        pair_difference_cents=difference, contribution_cents=difference,
    )


def _ledger_amounts(groups: Iterable[list[SourceRow]]) -> tuple[int, tuple[int, int]]:
    subtotal = usable = total = 0
    for group in groups:
        total += len(group)
        for row in group:
            if row.amount_cents is not None:
                subtotal += row.amount_cents
                usable += 1
    return subtotal, (usable, total)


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
            outcomes.append(_pair_rows(txn_id, left_group[0], right_group[0]))
            continue

        disposition = _quarantine_disposition(left_count, right_count)
        for row in left_group:
            outcomes.append(Outcome(
                txn_id, row, None, disposition,
                pair_difference_cents=None, contribution_cents=_require_amount(row),
            ))
        for row in right_group:
            outcomes.append(Outcome(
                txn_id, None, row, disposition,
                pair_difference_cents=None, contribution_cents=-_require_amount(row),
            ))

    left_subtotal, left_coverage = _ledger_amounts(left.values())
    right_subtotal, right_coverage = _ledger_amounts(right.values())
    return Reconciliation(
        outcomes=tuple(outcomes),
        left_known_subtotal_cents=left_subtotal,
        right_known_subtotal_cents=right_subtotal,
        left_coverage=left_coverage,
        right_coverage=right_coverage,
    )
