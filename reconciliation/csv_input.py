"""Read UTF-8 CSV ledgers with named columns and exact USD amounts."""

import csv
import re
from collections import Counter
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from types import MappingProxyType
from typing import BinaryIO, Literal

from .core import TXN_ID_FIELDS, SourceRow


_AMOUNT = re.compile(r"-?[0-9]+(?:\.([0-9]+))?")


def _amount_cents(text: str, location: str) -> int | None:
    if text == "":
        return None
    match = _AMOUNT.fullmatch(text)
    if match is None:
        raise ValueError(f"{location}: invalid amount text {text!r}")
    if len(match[1] or "") > 2:
        raise ValueError(f"{location}: excess precision in amount {text!r}")
    # With at most two decimal places, the denominator divides 100 exactly.
    numerator, denominator = Decimal(text).as_integer_ratio()
    return numerator * 100 // denominator


def _check_headers(headers: list[str], source: str, key_fields: tuple[str, ...]) -> None:
    counts = Counter(headers)
    for name in (*key_fields, "amount", "currency"):
        if name not in counts:
            raise ValueError(f"{source}: missing required header {name!r}")
    for name, count in counts.items():
        if count > 1:
            columns = ", ".join(
                str(position) for position, field in enumerate(headers, 1) if field == name
            )
            raise ValueError(f"{source}: duplicate header {name!r} at columns {columns}")


def _utf8_lines(stream: BinaryIO, source: str) -> Iterator[str]:
    offset = 0
    for block in stream:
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
    side: Literal["left", "right"],
    key_fields: tuple[str, ...] = TXN_ID_FIELDS,
) -> list[SourceRow]:
    source = f"{side} input {path}"
    prefix = "L" if side == "left" else "R"
    try:
        with Path(path).open("rb") as stream:
            reader = csv.reader(_utf8_lines(stream, source), strict=True)
            headers = next(reader, [])
            _check_headers(headers, source, key_fields)
            rows = []
            for number, values in enumerate(reader, 1):
                ref = f"{prefix}{number}"
                location = f"{source}, {ref}"
                if len(values) != len(headers):
                    raise ValueError(f"{location}: expected {len(headers)} fields, got {len(values)}")
                fields = dict(zip(headers, values, strict=True))
                if fields["currency"] != "USD":
                    raise ValueError(f"{location}: expected currency 'USD', got {fields['currency']!r}")
                cents = _amount_cents(fields["amount"], location)
                rows.append(SourceRow(ref, MappingProxyType(fields), cents))
            return rows
    except (OSError, csv.Error) as error:
        raise ValueError(f"{source}: {error}") from error
