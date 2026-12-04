"""Reconcile source rows by exact key fields and account for all usable USD cents."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from itertools import chain
from types import MappingProxyType
from typing import Literal


TXN_ID_FIELDS = ("txn_id",)
ACCOUNT_REF_FIELDS = ("account", "ref")

type Side = Literal["left", "right"]
type AmountStatus = Literal["equal", "within tolerance", "outside tolerance"]


@dataclass(frozen=True)
class Diagnostic:
    side: Side
    ref: str
    field: str
    raw: str
    reason: str


@dataclass(frozen=True)
class SourceRow:
    """Original decoded fields, a side-local reference and usable USD cents when known."""

    ref: str
    fields: Mapping[str, str]
    amount_cents: int | None
    dates: Mapping[str, date | None] = field(default_factory=dict)
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class Outcome:
    txn_id: str | tuple[str, ...]
    left: SourceRow | None
    right: SourceRow | None
    disposition: str
    pair_difference_cents: int | None
    contribution_cents: int | None
    amount_status: AmountStatus | None = None
    date_comparisons: Mapping[str, bool | None] = field(default_factory=dict)
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class Reconciliation:
    """Coverage is (usable rows, total rows). CSV results retain byte hashes and declarations."""

    outcomes: tuple[Outcome, ...]
    left_known_subtotal_cents: int
    right_known_subtotal_cents: int
    left_coverage: tuple[int, int]
    right_coverage: tuple[int, int]
    tolerance_cents: int = 0
    left_input_sha256: str | None = None
    right_input_sha256: str | None = None
    key_fields: tuple[str, ...] = TXN_ID_FIELDS
    left_headers: tuple[str, ...] | None = None
    right_headers: tuple[str, ...] | None = None
    date_fields: tuple[str, ...] | None = None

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


def _missing_key_fields(row: SourceRow, key_fields: tuple[str, ...]) -> list[str]:
    return [name for name in key_fields if row.fields[name].strip(" ") == ""]


def _missing_key_disposition(missing: list[str]) -> str:
    return f"Quarantine, missing {' and '.join(missing)}"


def _outcome_id(key: tuple[str, ...]) -> str | tuple[str, ...]:
    return key[0] if len(key) == 1 else key


def _partition_rows(
    rows: Iterable[SourceRow], key_fields: tuple[str, ...]
) -> tuple[dict[tuple[str, ...], list[SourceRow]], list[SourceRow]]:
    groups: dict[tuple[str, ...], list[SourceRow]] = {}
    incomplete = []
    for row in rows:
        if _missing_key_fields(row, key_fields):
            incomplete.append(row)
            continue
        key = tuple(row.fields[name] for name in key_fields)
        group = groups.setdefault(key, [])
        if group and key_fields == TXN_ID_FIELDS:
            raise ValueError(f"duplicate txn_id {key[0]!r} in {group[0].ref} and {row.ref}")
        group.append(row)
    return groups, incomplete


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


def _quarantine_row(
    txn_id: str | tuple[str, ...], row: SourceRow, side: Side, disposition: str
) -> Outcome:
    amount = row.amount_cents
    if side == "left":
        left, right, contribution = row, None, amount
    else:
        left, right, contribution = None, row, -amount if amount is not None else None
    return Outcome(
        txn_id, left, right, disposition,
        pair_difference_cents=None, contribution_cents=contribution,
        date_comparisons=MappingProxyType(dict.fromkeys(row.dates)), diagnostics=row.diagnostics,
    )


def _amount_status(difference: int, tolerance_cents: int) -> AmountStatus:
    if difference == 0:
        return "equal"
    if abs(difference) <= tolerance_cents:
        return "within tolerance"
    return "outside tolerance"


def _pair_rows(
    txn_id: str | tuple[str, ...], left: SourceRow, right: SourceRow, tolerance_cents: int
) -> Outcome:
    difference = None
    status = None
    if left.amount_cents is not None and right.amount_cents is not None:
        difference = left.amount_cents - right.amount_cents
        status = _amount_status(difference, tolerance_cents)

    dates = {}
    for name, left_date in left.dates.items():
        right_date = right.dates[name]
        dates[name] = None if left_date is None or right_date is None else left_date == right_date

    diagnostics = left.diagnostics + right.diagnostics
    left_currency, right_currency = left.fields["currency"], right.fields["currency"]
    if left_currency and right_currency and left_currency != right_currency:
        diagnostics += (
            Diagnostic("left", left.ref, "currency", left_currency, "currency mismatch"),
            Diagnostic("right", right.ref, "currency", right_currency, "currency mismatch"),
        )

    missing_amounts = [issue.side for issue in diagnostics if issue.reason == "missing amount"]
    if len(missing_amounts) == 1:
        disposition = f"Linked exception, missing {missing_amounts[0]} amount"
    elif diagnostics or difference is None:
        disposition = "Linked exception"
    else:
        disposition = "Paired, equal amounts" if difference == 0 else "Paired, changed amount"
    return Outcome(
        txn_id, left, right, disposition,
        pair_difference_cents=difference, contribution_cents=difference,
        amount_status=status, date_comparisons=MappingProxyType(dates), diagnostics=diagnostics,
    )


def _ledger_amounts(
    groups: Iterable[list[SourceRow]], incomplete: list[SourceRow]
) -> tuple[int, tuple[int, int]]:
    subtotal = usable = total = 0
    for rows in chain(groups, (incomplete,)):
        total += len(rows)
        for row in rows:
            if row.amount_cents is not None:
                subtotal += row.amount_cents
                usable += 1
    return subtotal, (usable, total)


def compare_rows(
    left_rows: Iterable[SourceRow],
    right_rows: Iterable[SourceRow],
    key_fields: tuple[str, ...] = TXN_ID_FIELDS,
    *,
    tolerance_cents: int = 0,
) -> Reconciliation:
    left, incomplete_left = _partition_rows(left_rows, key_fields)
    right, incomplete_right = _partition_rows(right_rows, key_fields)
    outcomes = []
    for side, rows in (("left", incomplete_left), ("right", incomplete_right)):
        for row in rows:
            key = tuple(row.fields[name] for name in key_fields)
            disposition = _missing_key_disposition(_missing_key_fields(row, key_fields))
            outcomes.append(_quarantine_row(_outcome_id(key), row, side, disposition))

    for key in sorted(left.keys() | right.keys()):
        left_group = left.get(key, ())
        right_group = right.get(key, ())
        left_count, right_count = len(left_group), len(right_group)
        txn_id = _outcome_id(key)
        if left_count == 1 and right_count == 1:
            outcomes.append(_pair_rows(txn_id, left_group[0], right_group[0], tolerance_cents))
            continue

        disposition = _quarantine_disposition(left_count, right_count)
        for row in left_group:
            outcomes.append(_quarantine_row(txn_id, row, "left", disposition))
        for row in right_group:
            outcomes.append(_quarantine_row(txn_id, row, "right", disposition))

    left_subtotal, left_coverage = _ledger_amounts(left.values(), incomplete_left)
    right_subtotal, right_coverage = _ledger_amounts(right.values(), incomplete_right)
    return Reconciliation(
        outcomes=tuple(outcomes),
        left_known_subtotal_cents=left_subtotal,
        right_known_subtotal_cents=right_subtotal,
        left_coverage=left_coverage,
        right_coverage=right_coverage,
        tolerance_cents=tolerance_cents,
        key_fields=key_fields,
    )
