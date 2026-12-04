"""Write a USD workbook and audit manifest from a completed reconciliation."""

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

from .core import (
    ACCOUNT_REF_FIELDS, TXN_ID_FIELDS, Diagnostic, Outcome, Reconciliation, SourceRow,
    _missing_key_fields,
)
from .csv_input import _amount_cents


_WORKBOOK = "reconciliation.xlsx"
_MAX_INTEGER = 999_999_999_999_999  # Excel has 15 decimal digits of precision.
_MAX_DATA_ROWS = 1_048_576 - 1  # Each sheet needs its header row.
# XML 1.0 forbids these controls and noncharacters. The pinned writer also
# emits literal CR, which XML readers normalize to LF.
_LOSSY_TEXT = re.compile(r"[\x00-\x08\x0b-\x1f\ud800-\udfff\ufffe\uffff]")
_OOXML_ESCAPE = re.compile(r"_x[0-9A-Fa-f]{4}_")

type _Summary = dict[str, str | int | None]


def _integer(value: int | None, field: str) -> int:
    if type(value) is not int or abs(value) > _MAX_INTEGER:
        raise ValueError(f"{field} requires an integer within ±{_MAX_INTEGER}")
    return value


def _text(sheet: Worksheet, value: str) -> Cell:
    if not isinstance(value, str) or not value or _LOSSY_TEXT.search(value):
        raise ValueError(f"{sheet.title} contains text that cannot round-trip through XLSX")
    if token := _OOXML_ESCAPE.search(value):
        raise ValueError(f"{sheet.title} contains the literal OOXML escape {token[0]!r}")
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


def _check_source_rows(result: Reconciliation, diagnostics: list[Diagnostic]) -> None:
    if diagnostics:
        complete_keys = set()
        for outcome in result.outcomes:
            row = outcome.left or outcome.right
            if row is None or _missing_key_fields(row, result.key_fields):
                continue
            if outcome.txn_id in complete_keys:
                raise ValueError("a missing amount requires a unique linked pair")
            complete_keys.add(outcome.txn_id)
    for side, rows, coverage in (
        ("left", (item.left for item in result.outcomes), result.left_coverage),
        ("right", (item.right for item in result.outcomes), result.right_coverage),
    ):
        refs = set()
        for row in rows:
            if row is None:
                continue
            if row.ref in refs:
                raise ValueError(f"repeated {side} source reference {row.ref!r}")
            refs.add(row.ref)
            parsed_cents, _ = _amount_cents(row.fields["amount"])
            if parsed_cents != row.amount_cents:
                raise ValueError(f"{side} {row.ref} amount text disagrees with its recorded cents")
        missing = sum(issue.side == side for issue in diagnostics)
        if coverage != (len(refs) - missing, len(refs)):
            raise ValueError(f"{side} coverage must account for each source row exactly once")


def _summary(result: Reconciliation, partial: bool) -> _Summary:
    if not partial and (result.left_total_cents is None or result.right_total_cents is None):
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
    if partial:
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


def _key_cells(sheet: Worksheet, key: tuple[str, ...]) -> tuple[Cell | None, ...]:
    return tuple(None if value == "" else _text(sheet, value) for value in key)


def _check_key(outcome: Outcome, row: SourceRow, key_fields: tuple[str, ...]) -> bool:
    """Check the disposition against the source fields and report whether the key is incomplete."""
    missing = _missing_key_fields(row, key_fields)
    if not missing:
        if outcome.disposition.startswith("Quarantine, missing ") and outcome.disposition not in (
            "Quarantine, missing left counterpart", "Quarantine, missing right counterpart",
        ):
            raise ValueError(f"{row.ref} has a complete key")
        return False

    reason = f"Quarantine, missing {' and '.join(missing)}"
    if outcome.disposition != reason:
        raise ValueError(f"{row.ref} requires disposition {reason!r}")
    if (outcome.left is not None and outcome.right is not None) or outcome.amount_status is not None:
        raise ValueError(f"{row.ref} requires an individual quarantine without an amount comparison")
    cents = _integer(row.amount_cents, "amount_cents")
    if outcome.contribution_cents != (cents if outcome.left is not None else -cents):
        raise ValueError(f"{row.ref} contribution disagrees with its signed source amount")
    return True


def _source_row(
    sheet: Worksheet, side: str, row: SourceRow,
    source_fields: tuple[str, ...], key: tuple[str, ...], missing: Diagnostic | None,
) -> None:
    if row.fields.keys() != set(source_fields):
        raise ValueError(f"{side} {row.ref} requires exactly {', '.join(source_fields)}")
    if row.dates or row.fields["currency"] != "USD":
        raise ValueError(f"{side} {row.ref} requires USD and no declared dates")
    if tuple(row.fields[field] for field in source_fields[:len(key)]) != key:
        raise ValueError(f"{side} {row.ref} key does not match its outcome")
    raw = row.fields["amount"]
    if missing is not None and missing.side == side:
        if row.diagnostics != (missing,) or raw != "" or row.amount_cents is not None:
            raise ValueError(f"{side} {row.ref} does not match its missing-amount diagnostic")
        amount = None
    else:
        if row.diagnostics or type(row.amount_cents) is not int:
            raise ValueError(f"{side} {row.ref} requires a usable USD amount")
        amount = _text(sheet, raw)
    sheet.append((
        _text(sheet, side), _text(sheet, row.ref), *_key_cells(sheet, key),
        amount, _text(sheet, row.fields["currency"]),
    ))


def _linked_missing_amount(outcome: Outcome) -> Diagnostic:
    left, right = outcome.left, outcome.right
    if not isinstance(outcome.txn_id, str) or left is None or right is None:
        raise ValueError("a missing amount requires a linked scalar pair")
    side, row = ("left", left) if left.amount_cents is None else ("right", right)
    if outcome.diagnostics != (Diagnostic(side, row.ref, "amount", "", "missing amount"),):
        raise ValueError("expected one missing-amount diagnostic for the affected side and row")
    if (
        outcome.disposition != f"Linked exception, missing {side} amount"
        or outcome.pair_difference_cents is not None or outcome.contribution_cents is not None
        or outcome.amount_status is not None
    ):
        raise ValueError("missing-amount diagnostic disagrees with the linked outcome")
    return outcome.diagnostics[0]


def _outcome_row(sheet: Worksheet, outcome: Outcome, key: tuple[str, ...]) -> Diagnostic | None:
    if outcome.date_comparisons:
        raise ValueError("date comparisons require a wider export schema")
    left, right = outcome.left, outcome.right
    difference = outcome.pair_difference_cents
    if left is None and right is None:
        raise ValueError("an outcome requires a source row")
    contribution = outcome.contribution_cents
    missing = _linked_missing_amount(outcome) if outcome.diagnostics else None
    if missing is None:
        contribution = _integer(contribution, "contribution_cents")
        if left is not None and right is not None:
            difference = _integer(difference, "pair_difference_cents")
        elif difference is not None:
            raise ValueError("a one-sided outcome cannot have a pair difference")
    sheet.append((
        *_key_cells(sheet, key), _text(sheet, outcome.disposition),
        _text(sheet, left.ref) if left is not None else None,
        _text(sheet, right.ref) if right is not None else None,
        difference, contribution,
    ))
    return missing


def _write_workbook(path: Path, result: Reconciliation) -> tuple[_Summary, list[dict[str, str]]]:
    source_count = result.left_coverage[1] + result.right_coverage[1]
    if max(len(result.outcomes), source_count) > _MAX_DATA_ROWS:
        raise ValueError("outcomes or source rows exceed the XLSX worksheet row limit")
    with closing(Workbook()) as book:
        metrics = book.active
        metrics.title = "Summary"
        _header(metrics, ("metric", "value"), (28, 22))
        key_fields = result.key_fields
        key_widths = (24,) * len(key_fields)
        outcomes = book.create_sheet("Outcomes")
        _header(
            outcomes,
            (*key_fields, "disposition", "left_ref", "right_ref",
             "pair_difference_cents", "contribution_cents"),
            (*key_widths, 44, 14, 14, 24, 23),
        )
        sources = book.create_sheet("Source rows")
        source_fields = (*key_fields, "amount", "currency")
        ref_header = "ref" if key_fields == TXN_ID_FIELDS else "source_ref"
        _header(sources, ("side", ref_header, *source_fields), (12, 14, *key_widths, 24, 12))
        diagnostics = []
        has_incomplete_keys = False
        for outcome in result.outcomes:
            key = _key_values(outcome.txn_id, key_fields)
            missing = _outcome_row(outcomes, outcome, key)
            for side, row in (("left", outcome.left), ("right", outcome.right)):
                if row is not None:
                    _source_row(sources, side, row, source_fields, key, missing)
                    if _check_key(outcome, row, key_fields):
                        has_incomplete_keys = True
            if missing is not None:
                diagnostics.append(missing)

        if diagnostics or has_incomplete_keys:
            _check_source_rows(result, diagnostics)
        summary = _summary(result, partial=bool(diagnostics))
        for metric, value in summary.items():
            metrics.append((metric, value))
        records = [
            {"side": issue.side, "source_ref": issue.ref, "field": issue.field,
             "raw_value": issue.raw, "reason": issue.reason} for issue in diagnostics
        ]
        if records:
            issues = book.create_sheet("Diagnostics")
            _header(issues, tuple(records[0]), (12, 14, 18, 24, 30))
            for record in records:
                issues.append(
                    _text(issues, value) if value != "" else None for value in record.values()
                )
        book.save(path)
    return summary, records


def write_export(result: Reconciliation, output_dir: str | Path) -> None:
    """Publish a completed reconciliation as a USD workbook and audit manifest.

    output_dir names a new directory under an existing parent. An occupied name
    raises FileExistsError. Data the selected sheets cannot retain raises ValueError.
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

        if result.key_fields not in (TXN_ID_FIELDS, ACCOUNT_REF_FIELDS):
            raise ValueError(f"unsupported export key_fields: {result.key_fields!r}")

        draft = Path(mkdtemp(dir=destination.parent, prefix=".reconciliation-"))
        rollback.callback(rmtree, draft)
        workbook = draft / _WORKBOOK
        summary, diagnostics = _write_workbook(workbook, result)
        with workbook.open("rb") as stream:
            workbook_hash = file_digest(stream, "sha256").hexdigest()
        if diagnostics:
            schema = {
                "schema_version": 3, "key_fields": list(result.key_fields),
                "diagnostics": diagnostics,
            }
        elif result.key_fields == ACCOUNT_REF_FIELDS:
            schema = {"schema_version": 2, "key_fields": list(result.key_fields)}
        else:
            schema = {"schema_version": 1}
        manifest = {
            **schema,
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
