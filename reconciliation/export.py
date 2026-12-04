"""Write the Example 1 workbook and audit manifest from a completed reconciliation."""

import json
import re
from contextlib import ExitStack, closing
from hashlib import file_digest
from pathlib import Path
from shutil import rmtree
from tempfile import mkdtemp

from openpyxl import Workbook
from openpyxl.cell import Cell
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.worksheet import Worksheet

from .core import Outcome, Reconciliation, SourceRow


_WORKBOOK = "reconciliation.xlsx"
_SOURCE_FIELDS = ("txn_id", "amount", "currency")
_MAX_INTEGER = 999_999_999_999_999  # Excel has 15 decimal digits of precision.
_MAX_DATA_ROWS = 1_048_576 - 1  # Each sheet needs its header row.
# XML 1.0 forbids these controls and noncharacters. The pinned writer also
# emits literal CR, which XML readers normalize to LF.
_LOSSY_TEXT = re.compile(r"[\x00-\x08\x0b-\x1f\ud800-\udfff\ufffe\uffff]")


def _integer(value: int | None, field: str) -> int:
    if type(value) is not int or abs(value) > _MAX_INTEGER:
        raise ValueError(f"{field} requires an integer within ±{_MAX_INTEGER}")
    return value


def _text(sheet: Worksheet, value: str) -> Cell:
    if not isinstance(value, str) or not value or _LOSSY_TEXT.search(value):
        raise ValueError(f"{sheet.title} contains text that cannot round-trip through XLSX")
    if len(value.encode("utf-16-le")) > 2 * 32767:
        raise ValueError(f"{sheet.title} contains text longer than 32767 UTF-16 code units")
    cell = Cell(sheet, value=value)
    # openpyxl infers formulas and Excel errors from some strings at assignment.
    cell.data_type = "s"
    return cell


def _header(sheet: Worksheet, names: tuple[str, ...], widths: tuple[int, ...]) -> None:
    sheet.append(names)
    font = Font(bold=True, color="FFFFFF")
    fill = PatternFill("solid", fgColor="274762")
    for cell, width in zip(sheet[1], widths, strict=True):
        cell.font = font
        cell.fill = fill
        sheet.column_dimensions[cell.column_letter].width = width
    sheet.freeze_panes = "A2"


def _summary(result: Reconciliation) -> dict[str, str | int]:
    if result.left_total_cents is None or result.right_total_cents is None:
        raise ValueError("export requires complete USD totals on both sides")
    numbers = {
        "tolerance_cents": result.tolerance_cents,
        "left_total_cents": result.left_total_cents,
        "right_total_cents": result.right_total_cents,
        "ledger_difference_cents": result.ledger_difference_cents,
        "left_row_count": result.left_coverage[1],
        "right_row_count": result.right_coverage[1],
        "outcome_count": len(result.outcomes),
    }
    source_count = result.left_coverage[1] + result.right_coverage[1]
    if max(len(result.outcomes), source_count) > _MAX_DATA_ROWS:
        raise ValueError("outcomes or source rows exceed the XLSX worksheet row limit")
    return {
        "currency": "USD",
        **{name: _integer(value, name) for name, value in numbers.items()},
    }


def _source_row(sheet: Worksheet, side: str, row: SourceRow) -> None:
    if row.fields.keys() != set(_SOURCE_FIELDS):
        raise ValueError(f"{side} {row.ref} requires exactly txn_id, amount and currency")
    if row.diagnostics or row.dates:
        raise ValueError(f"{side} {row.ref} has diagnostics or declared dates")
    if row.amount_cents is None or row.fields["currency"] != "USD":
        raise ValueError(f"{side} {row.ref} requires a usable USD amount")
    values = (side, row.ref, *(row.fields[field] for field in _SOURCE_FIELDS))
    sheet.append(_text(sheet, value) for value in values)


def _outcome_row(sheet: Worksheet, outcome: Outcome) -> None:
    if not isinstance(outcome.txn_id, str) or not outcome.txn_id.strip(" "):
        raise ValueError("export requires a nonblank scalar txn_id")
    if outcome.diagnostics or outcome.date_comparisons:
        raise ValueError("outcome diagnostics and date comparisons require a wider export schema")
    left, right = outcome.left, outcome.right
    difference = outcome.pair_difference_cents
    if left is None and right is None:
        raise ValueError("an outcome requires a source row")
    if left is not None and right is not None:
        difference = _integer(difference, "pair_difference_cents")
    elif difference is not None:
        raise ValueError("a one-sided outcome cannot have a pair difference")
    sheet.append((
        _text(sheet, outcome.txn_id), _text(sheet, outcome.disposition),
        _text(sheet, left.ref) if left is not None else None,
        _text(sheet, right.ref) if right is not None else None,
        difference, _integer(outcome.contribution_cents, "contribution_cents"),
    ))


def _write_workbook(path: Path, result: Reconciliation, summary: dict[str, str | int]) -> None:
    with closing(Workbook()) as book:
        metrics = book.active
        metrics.title = "Summary"
        _header(metrics, ("metric", "value"), (28, 22))
        for metric, value in summary.items():
            metrics.append((metric, value))

        outcomes = book.create_sheet("Outcomes")
        _header(
            outcomes,
            ("txn_id", "disposition", "left_ref", "right_ref",
             "pair_difference_cents", "contribution_cents"),
            (24, 44, 14, 14, 24, 23),
        )
        sources = book.create_sheet("Source rows")
        _header(sources, ("side", "ref", *_SOURCE_FIELDS), (12, 14, 24, 24, 12))
        for outcome in result.outcomes:
            _outcome_row(outcomes, outcome)
            for side, row in (("left", outcome.left), ("right", outcome.right)):
                if row is not None:
                    _source_row(sources, side, row)
        book.save(path)


def write_export(result: Reconciliation, output_dir: str | Path) -> None:
    """Publish a complete scalar-key USD reconciliation and its two input hashes.

    output_dir names a new directory under an existing parent. An occupied name
    raises FileExistsError. Data the Example 1 sheets cannot retain raises ValueError.
    """
    destination = Path(output_dir)
    with ExitStack() as rollback:
        destination.mkdir(mode=0o700)  # Only the caller that acquired the name may release it.
        rollback.callback(destination.rmdir)
        inputs = {}
        for side, digest in (
            ("left", result.left_input_sha256), ("right", result.right_input_sha256),
        ):
            if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise ValueError(f"{side} input requires a 64-character lowercase SHA-256 digest")
            inputs[side] = {"sha256": digest}

        summary = _summary(result)
        draft = Path(mkdtemp(dir=destination.parent, prefix=".reconciliation-"))
        rollback.callback(rmtree, draft)
        workbook = draft / _WORKBOOK
        _write_workbook(workbook, result, summary)
        with workbook.open("rb") as stream:
            workbook_hash = file_digest(stream, "sha256").hexdigest()
        manifest = {
            "schema_version": 1,
            "inputs": inputs,
            "workbook": {"filename": _WORKBOOK, "sha256": workbook_hash},
            "summary": summary,
        }
        with (draft / "manifest.json").open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(manifest, stream, indent=2)
            stream.write("\n")
        # On the local POSIX filesystem, replace our empty reservation with
        # the complete directory in one rename. Both files are closed.
        draft.replace(destination)
        rollback.pop_all()
