"""Validate and project a held reconciliation into audit records and worksheet rows."""

from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass

from .core import (
    TXN_ID_FIELDS, Diagnostic, Outcome, Reconciliation, Side, SourceRow,
    _missing_key_disposition, _missing_key_fields, _outcome_id, _pair_rows, _quarantine_disposition,
    _quarantine_row,
)
from .csv_input import _check_headers, _source_row as parse_source_row, _validate_date_fields


_MAX_INTEGER = 999_999_999_999_999  # Excel has 15 decimal digits of precision.
_OUTCOME_COLUMNS = (
    "disposition", "left_ref", "right_ref", "pair_difference_cents", "contribution_cents",
)
_DIAGNOSTIC_COLUMNS = ("side", "source_ref", "field", "raw_value", "reason")

type CellValue = str | int | bool | None
type Summary = dict[str, str | int | None]


def _integer(value: int | None, field: str) -> int:
    if type(value) is not int or abs(value) > _MAX_INTEGER:
        raise ValueError(f"{field} requires an integer within ±{_MAX_INTEGER}")
    return value


def _summary(result: Reconciliation, include_coverage: bool) -> Summary:
    if not include_coverage and (result.left_total_cents is None or result.right_total_cents is None):
        raise ValueError("incomplete USD coverage requires linked missing amounts")
    numbers = {
        "tolerance_cents": result.tolerance_cents,
        "left_total_cents": result.left_total_cents,
        "right_total_cents": result.right_total_cents,
        "ledger_difference_cents": result.ledger_difference_cents,
        "left_row_count": result.left_coverage[1],
        "right_row_count": result.right_coverage[1],
        "outcome_count": len(result.outcomes),
    }
    if include_coverage:
        numbers.update(
            left_known_subtotal_cents=result.left_known_subtotal_cents,
            right_known_subtotal_cents=result.right_known_subtotal_cents,
            left_usable_row_count=result.left_coverage[0],
            right_usable_row_count=result.right_coverage[0],
        )
    nullable = ("left_total_cents", "right_total_cents", "ledger_difference_cents")
    return {
        "currency": "USD",
        **{name: None if name in nullable and value is None else _integer(value, name)
           for name, value in numbers.items()},
    }


def _key_values(txn_id: str | tuple[str, ...], key_fields: tuple[str, ...]) -> tuple[str, ...]:
    if key_fields == TXN_ID_FIELDS:
        if not isinstance(txn_id, str):
            raise ValueError("export requires a scalar text txn_id")
        return (txn_id,)
    if not isinstance(txn_id, tuple) or len(txn_id) != len(key_fields):
        raise ValueError(f"outcome requires an ordered tuple for {key_fields!r}")
    if any(not isinstance(value, str) for value in txn_id):
        raise ValueError(f"outcome requires text for each of {key_fields!r}")
    return txn_id


def diagnostic_record(issue: Diagnostic) -> dict[str, str]:
    return {"side": issue.side, "source_ref": issue.ref, "field": issue.field,
            "raw_value": issue.raw, "reason": issue.reason}


def _outcome_record(outcome: Outcome, key: tuple[str, ...]) -> dict:
    return {
        "key": list(key), "disposition": outcome.disposition,
        "left_ref": outcome.left.ref if outcome.left is not None else None,
        "right_ref": outcome.right.ref if outcome.right is not None else None,
        "pair_difference_cents": outcome.pair_difference_cents,
        "contribution_cents": outcome.contribution_cents,
    }


def _declaration(names: tuple[str, ...] | None, label: str) -> tuple[str, ...]:
    if not isinstance(names, (tuple, list)) or any(not isinstance(name, str) for name in names):
        raise ValueError(f"full export requires the original {label}")
    return tuple(names)


def _check_diagnostics(
    actual: tuple[Diagnostic, ...], expected: tuple[Diagnostic, ...], where: str,
) -> None:
    if actual == expected:
        return
    if isinstance(actual, tuple):
        try:
            if Counter(actual) == Counter(expected):
                return
        except TypeError as error:
            raise ValueError(f"{where} has malformed diagnostics") from error
    raise ValueError(f"{where} diagnostics disagree with its source fields")


def _check_row(row: SourceRow, side: Side, names: set[str], dates: tuple[str, ...]) -> None:
    if (
        not isinstance(row.fields, Mapping) or row.fields.keys() != names
        or any(not isinstance(value, str) for value in row.fields.values())
    ):
        raise ValueError(f"{side} {row.ref} fields disagree with its declared CSV headers")
    # Use the reader's exact currency, decimal and calendar rules on the held text.
    parsed = parse_source_row(side, row.ref, row.fields, dates)
    if row.amount_cents != parsed.amount_cents or type(row.amount_cents) is not type(parsed.amount_cents):
        raise ValueError(f"{side} {row.ref} usable USD cents disagree with its source fields")
    if row.dates != parsed.dates:
        raise ValueError(f"{side} {row.ref} dates disagree with its source fields")
    _check_diagnostics(row.diagnostics, parsed.diagnostics, f"{side} {row.ref}")


def _check_ledger(
    result: Reconciliation, side: Side, headers: tuple[str, ...], dates: tuple[str, ...],
    coverage: tuple[int, int], known_subtotal: int,
) -> Counter:
    _check_headers(headers, f"{side} input", (*result.key_fields, "amount", "currency", *dates))
    names = set(headers)
    refs = set()
    counts = Counter()
    usable = subtotal = 0
    for outcome in result.outcomes:
        if not isinstance(outcome, Outcome):
            raise ValueError("full export requires an Outcome for each disposition")
        row = getattr(outcome, side)
        if row is None:
            continue
        if not isinstance(row, SourceRow) or not isinstance(row.ref, str) or row.ref in refs:
            raise ValueError(f"invalid or repeated {side} source reference")
        refs.add(row.ref)
        _check_row(row, side, names, dates)
        key = tuple(row.fields[name] for name in result.key_fields)
        if outcome.txn_id != _outcome_id(key):
            raise ValueError(f"{side} {row.ref} key does not match its outcome")
        counts[key] += 1
        if row.amount_cents is not None:
            usable += 1
            subtotal += row.amount_cents

    prefix = "L" if side == "left" else "R"
    if any(f"{prefix}{i}" not in refs for i in range(1, len(refs) + 1)):
        raise ValueError(f"{side} source references must cover each original record position")
    if coverage != (usable, len(refs)) or known_subtotal != subtotal:
        raise ValueError(f"{side} coverage or known subtotal disagrees with its source rows")
    return counts


def _check_outcome(
    item: Outcome, key_fields: tuple[str, ...], tolerance: int, left_count: int, right_count: int,
) -> None:
    left, right = item.left, item.right
    row = left or right
    if row is None:
        raise ValueError("an outcome requires a source row")
    missing = _missing_key_fields(row, key_fields)
    if not missing and key_fields == TXN_ID_FIELDS and max(left_count, right_count) > 1:
        raise ValueError("a complete scalar txn_id must be unique on each side")

    # Check the existing links against group sizes. Reuse the core on just the
    # retained row or pair to verify derived facts without matching the ledgers again.
    if not missing and (left_count, right_count) == (1, 1):
        if left is None or right is None:
            raise ValueError("a unique key on both sides requires a linked pair")
        expected = _pair_rows(item.txn_id, left, right, tolerance)
    else:
        if left is not None and right is not None:
            raise ValueError("a quarantined row cannot form a pair")
        reason = (_missing_key_disposition(missing) if missing
                  else _quarantine_disposition(left_count, right_count))
        expected = _quarantine_row(item.txn_id, row, "left" if left is not None else "right", reason)

    for name in ("pair_difference_cents", "contribution_cents"):
        value = getattr(item, name)
        if value is not None:
            _integer(value, name)
        if value != getattr(expected, name):
            raise ValueError(f"{row.ref} {name} disagrees with its signed source amounts")
    if item.disposition != expected.disposition or item.amount_status != expected.amount_status:
        raise ValueError(f"{row.ref} disposition or amount status disagrees with its comparison")
    if (
        not isinstance(item.date_comparisons, Mapping)
        or item.date_comparisons != expected.date_comparisons
        or any(v is not None and type(v) is not bool for v in item.date_comparisons.values())
    ):
        raise ValueError(f"{row.ref} date comparisons disagree with its declared dates")
    _check_diagnostics(item.diagnostics, expected.diagnostics, f"{row.ref} outcome")


def project_full(result: Reconciliation) -> dict:
    """Verify the existing links and return the v4 audit fields shared with the workbook."""
    if not isinstance(result.outcomes, (tuple, list)):
        raise ValueError("full export requires the completed outcomes")
    dates = _validate_date_fields(_declaration(result.date_fields, "date fields"), result.key_fields)
    left = _declaration(result.left_headers, "left headers")
    right = _declaration(result.right_headers, "right headers")
    if _integer(result.tolerance_cents, "tolerance_cents") < 0:
        raise ValueError("tolerance_cents must be nonnegative")
    left_counts = _check_ledger(result, "left", left, dates, result.left_coverage,
                                result.left_known_subtotal_cents)
    right_counts = _check_ledger(result, "right", right, dates, result.right_coverage,
                                 result.right_known_subtotal_cents)
    outcomes = []
    diagnostics = []
    for item in result.outcomes:
        key = _key_values(item.txn_id, result.key_fields)
        _check_outcome(item, result.key_fields, result.tolerance_cents,
                       left_counts[key], right_counts[key])
        record = _outcome_record(item, key)
        record.update(amount_status=item.amount_status, date_comparisons=dict(item.date_comparisons))
        outcomes.append(record)
        diagnostics.extend(diagnostic_record(issue) for issue in item.diagnostics)

    used = set(left) | set(right)
    metadata = {}
    for name in ("side", "source_ref"):
        label = name
        while label in used:
            label = "@" + label
        metadata[name] = label
        used.add(label)
    return {
        "schema_version": 4, "key_fields": list(result.key_fields), "date_fields": list(dates),
        "source_headers": {"left": list(left), "right": list(right)},
        "source_metadata_columns": metadata,
        "diagnostics": diagnostics, "outcomes": outcomes,
    }


@dataclass(frozen=True)
class SheetRows:
    title: str
    headers: tuple[str, ...]
    widths: tuple[int, ...]
    count: int
    rows: Iterable[Iterable[CellValue]]


def _source_rows(result: Reconciliation, fields: tuple[str, ...]) -> Iterator[tuple]:
    for item in result.outcomes:
        for side, row in (("left", item.left), ("right", item.right)):
            if row is not None:
                yield (side, row.ref, *(row.fields.get(name) for name in fields))


def worksheets(result: Reconciliation, manifest: dict) -> Iterator[SheetRows]:
    summary = manifest["summary"]
    yield SheetRows("Summary", ("metric", "value"), (28, 22), len(summary), summary.items())

    keys = result.key_fields
    columns = _OUTCOME_COLUMNS
    widths = (44, 14, 14, 24, 23)
    if manifest["schema_version"] == 4:
        columns += ("amount_status",)
        widths += (22,)
        records = manifest["outcomes"]
        headers = manifest["source_headers"]
        fields = tuple(dict.fromkeys((*headers["left"], *headers["right"])))
        metadata = manifest["source_metadata_columns"]
        labels = (metadata["side"], metadata["source_ref"])
    else:
        records = (_outcome_record(item, _key_values(item.txn_id, keys)) for item in result.outcomes)
        fields = (*keys, "amount", "currency")
        labels = ("side", "ref" if keys == TXN_ID_FIELDS else "source_ref")

    yield SheetRows(
        "Outcomes", (*keys, *columns), (24,) * len(keys) + widths, len(result.outcomes),
        ((*record["key"], *(record[name] for name in columns)) for record in records),
    )
    yield SheetRows(
        "Source rows", (*labels, *fields),
        (12, 14, *(12 if name == "currency" else 24 for name in fields)),
        result.left_coverage[1] + result.right_coverage[1], _source_rows(result, fields),
    )
    if "diagnostics" in manifest:
        issues = manifest["diagnostics"]
        yield SheetRows(
            "Diagnostics", _DIAGNOSTIC_COLUMNS, (12, 14, 18, 24, 30), len(issues),
            (tuple(issue[name] for name in _DIAGNOSTIC_COLUMNS) for issue in issues),
        )
    if "date_fields" in manifest:
        dates = manifest["date_fields"]
        yield SheetRows(
            "Date comparisons", ("left_ref", "right_ref", "field", "equal"), (14, 14, 24, 12),
            len(result.outcomes) * len(dates),
            ((record["left_ref"], record["right_ref"], name, record["date_comparisons"][name])
             for record in records for name in dates),
        )
