"""Read UTF-8 CSV ledgers with named columns and exact USD amounts."""

import csv
import re
from collections import Counter
from decimal import Decimal
from pathlib import Path
from types import MappingProxyType
from typing import Literal

from .core import ACCOUNT_REF_FIELDS, TXN_ID_FIELDS, SourceRow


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


def read_ledger(
    path: str | Path,
    side: Literal["left", "right"],
    key_fields: tuple[str, ...] = TXN_ID_FIELDS,
) -> list[SourceRow]:
    source = f"{side} input {path}"
    prefix = "L" if side == "left" else "R"
    try:
        with Path(path).open(encoding="utf-8", newline="") as stream:
            reader = csv.reader(stream, strict=True)
            headers = next(reader, [])
            _check_headers(headers, source, key_fields)
            rows = []
            for number, values in enumerate(reader, 1):
                ref = f"{prefix}{number}"
                location = f"{source}, {ref}"
                if len(values) != len(headers):
                    raise ValueError(f"{location}: expected {len(headers)} fields, got {len(values)}")
                fields = dict(zip(headers, values, strict=True))
                for name in key_fields:
                    value = fields[name]
                    if value.isspace() or (value == "" and key_fields != ACCOUNT_REF_FIELDS):
                        raise ValueError(f"{location}: expected a nonblank {name}, got {value!r}")
                if fields["currency"] != "USD":
                    raise ValueError(f"{location}: expected currency 'USD', got {fields['currency']!r}")
                cents = _amount_cents(fields["amount"], location)
                rows.append(SourceRow(ref, MappingProxyType(fields), cents))
            return rows
    except (OSError, UnicodeDecodeError, csv.Error) as error:
        raise ValueError(f"{source}: {error}") from error
