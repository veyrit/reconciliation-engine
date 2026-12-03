"""Read UTF-8 CSV ledgers with named columns and exact USD amounts."""

import csv
import re
from collections import Counter
from collections.abc import Callable, Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import MappingProxyType
from typing import BinaryIO

from .core import TXN_ID_FIELDS, Diagnostic, Side, SourceRow


_AMOUNT = re.compile(r"-?[0-9]+(?:\.([0-9]+))?")


def _amount_cents(text: str) -> tuple[int | None, str | None]:
    if text == "":
        return None, "missing amount"
    match = _AMOUNT.fullmatch(text)
    if match is None:
        return None, "invalid amount text"
    if len(match[1] or "") > 2:
        return None, "excess precision"
    # With at most two decimal places, the denominator divides 100 exactly.
    numerator, denominator = Decimal(text).as_integer_ratio()
    return numerator * 100 // denominator, None


def _parse_date(text: str) -> date | None:
    try:
        value = date.fromisoformat(text)
    except ValueError:
        return None
    # fromisoformat also accepts compact and ISO week dates. Require the canonical spelling.
    return value if value.isoformat() == text else None


def _source_row(
    side: Side, ref: str, fields: dict[str, str], date_fields: tuple[str, ...]
) -> SourceRow:
    diagnostics = []
    cents, reason = _amount_cents(fields["amount"])
    if reason is not None:
        diagnostics.append(Diagnostic(side, ref, "amount", fields["amount"], reason))

    currency = fields["currency"]
    if currency != "USD":
        reason = "missing currency" if currency == "" else "unsupported currency"
        diagnostics.append(Diagnostic(side, ref, "currency", currency, reason))
        cents = None

    dates = {name: _parse_date(fields[name]) for name in date_fields}
    for name, value in dates.items():
        if value is None:
            diagnostics.append(Diagnostic(side, ref, name, fields[name], "invalid date"))
    return SourceRow(
        ref, MappingProxyType(fields), cents,
        dates=MappingProxyType(dates), diagnostics=tuple(diagnostics),
    )


def _check_headers(headers: list[str], source: str, required: tuple[str, ...]) -> None:
    counts = Counter(headers)
    for name in required:
        if name not in counts:
            raise ValueError(f"{source}: missing required header {name!r}")
    for name, count in counts.items():
        if count > 1:
            columns = ", ".join(
                str(position) for position, field in enumerate(headers, 1) if field == name
            )
            raise ValueError(f"{source}: duplicate header {name!r} at columns {columns}")


def _utf8_lines(
    stream: BinaryIO, source: str, update_hash: Callable[[bytes], None] | None = None
) -> Iterator[str]:
    offset = 0
    for block in stream:
        if update_hash is not None:
            update_hash(block)
        # Binary iteration stops at LF. Split bare CR lines too, keeping the
        # original terminators for the CSV reader and its quoted fields.
        for line in block.splitlines(keepends=True):
            try:
                decoded = line.decode("utf-8")
            except UnicodeDecodeError as error:
                position = offset + error.start
                raise ValueError(f"{source}: invalid UTF-8 at byte offset {position}") from error
            offset += len(line)
            yield decoded


def read_ledger(
    path: str | Path,
    side: Side,
    key_fields: tuple[str, ...] = TXN_ID_FIELDS,
    date_fields: tuple[str, ...] = (),
    *,
    update_hash: Callable[[bytes], None] | None = None,
) -> list[SourceRow]:
    """Parse the ledger, passing each original binary block to update_hash when supplied."""
    source = f"{side} input {path}"
    prefix = "L" if side == "left" else "R"
    try:
        with Path(path).open("rb") as stream:
            reader = csv.reader(_utf8_lines(stream, source, update_hash), strict=True)
            headers = next(reader, [])
            _check_headers(headers, source, (*key_fields, "amount", "currency", *date_fields))
            rows = []
            for number, values in enumerate(reader, 1):
                ref = f"{prefix}{number}"
                location = f"{source}, {ref}"
                if len(values) != len(headers):
                    raise ValueError(f"{location}: expected {len(headers)} fields, got {len(values)}")
                fields = dict(zip(headers, values, strict=True))
                rows.append(_source_row(side, ref, fields, date_fields))
            return rows
    except (OSError, csv.Error) as error:
        raise ValueError(f"{source}: {error}") from error
