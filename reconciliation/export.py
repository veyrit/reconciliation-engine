"""Write a USD workbook and audit manifest from a completed reconciliation."""

import json
import re
from contextlib import ExitStack, closing
from datetime import UTC, datetime
from hashlib import file_digest
from pathlib import Path
from shutil import rmtree
from tempfile import mkdtemp
from zipfile import ZIP_DEFLATED, ZipFile

from openpyxl import Workbook
from openpyxl.cell import Cell, WriteOnlyCell
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet._write_only import WriteOnlyWorksheet
from openpyxl.worksheet._writer import WorksheetWriter
from openpyxl.worksheet.dimensions import SheetDimension
from openpyxl.writer.excel import ExcelWriter

from .core import (
    ACCOUNT_REF_FIELDS, TXN_ID_FIELDS, Diagnostic, Outcome, Reconciliation, SourceRow,
    _missing_key_disposition, _missing_key_fields,
)
from .csv_input import _amount_cents
from .export_rows import (
    CellValue, SheetRows, _integer, _key_values, _summary, diagnostic_record, project_full, worksheets,
)


_WORKBOOK = "reconciliation.xlsx"
_MAX_COLUMNS = 16_384
_MAX_DATA_ROWS = 1_048_576 - 1  # Each sheet needs its header row.
# XML 1.0 forbids these controls and noncharacters. The pinned writer also
# emits literal CR, which XML readers normalize to LF.
_LOSSY_TEXT = re.compile(r"[\x00-\x08\x0b-\x1f\ud800-\udfff\ufffe\uffff]")
_OOXML_ESCAPE = re.compile(r"_x[0-9A-Fa-f]{4}_")


def _text(sheet: WriteOnlyWorksheet, value: str) -> str | Cell:
    if not isinstance(value, str) or not value or _LOSSY_TEXT.search(value):
        raise ValueError(f"{sheet.title} contains text that cannot round-trip through XLSX")
    if token := _OOXML_ESCAPE.search(value):
        raise ValueError(f"{sheet.title} contains the literal OOXML escape {token[0]!r}")
    if len(value.encode("utf-16-le")) > 2 * 32767:
        raise ValueError(f"{sheet.title} contains text longer than 32767 UTF-16 code units")
    # Let append bind ordinary strings once. Force formula- and error-like
    # text to a string cell with valid coordinates until append positions it.
    if type(value) is str and not value.startswith(("=", "#")):
        return value
    cell = WriteOnlyCell(sheet, value=value)
    cell.data_type = "s"
    return cell


def _cell(sheet: WriteOnlyWorksheet, value: CellValue) -> Cell | CellValue:
    if value is None or value == "":
        return None
    if isinstance(value, str):
        return _text(sheet, value)
    if type(value) is bool:
        return value
    return _integer(value, sheet.title)


def _header_cells(sheet: WriteOnlyWorksheet, table: SheetRows) -> list[Cell]:
    sheet.freeze_panes = "A2"
    font = Font(bold=True, color="FFFFFF")
    fill = PatternFill("solid", fgColor="274762")
    cells = []
    for col, (name, width) in enumerate(zip(table.headers, table.widths, strict=True), 1):
        sheet.column_dimensions[get_column_letter(col)].width = width
        value = _cell(sheet, name)
        cell = value if isinstance(value, Cell) else WriteOnlyCell(sheet, value=value)
        cell.font = font
        cell.fill = fill
        cells.append(cell)
    return cells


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


def _check_key(outcome: Outcome, row: SourceRow, key_fields: tuple[str, ...]) -> bool:
    """Check the disposition against the source fields and report whether the key is incomplete."""
    missing = _missing_key_fields(row, key_fields)
    if not missing:
        if outcome.disposition.startswith("Quarantine, missing ") and outcome.disposition not in (
            "Quarantine, missing left counterpart", "Quarantine, missing right counterpart",
        ):
            raise ValueError(f"{row.ref} has a complete key")
        return False

    reason = _missing_key_disposition(missing)
    if outcome.disposition != reason:
        raise ValueError(f"{row.ref} requires disposition {reason!r}")
    if (outcome.left is not None and outcome.right is not None) or outcome.amount_status is not None:
        raise ValueError(f"{row.ref} requires an individual quarantine without an amount comparison")
    cents = _integer(row.amount_cents, "amount_cents")
    if outcome.contribution_cents != (cents if outcome.left is not None else -cents):
        raise ValueError(f"{row.ref} contribution disagrees with its signed source amount")
    return True


def _check_legacy_row(
    side: str, row: SourceRow, source_fields: tuple[str, ...],
    key: tuple[str, ...], missing: Diagnostic | None,
) -> None:
    if not isinstance(row.ref, str) or not row.ref:
        raise ValueError(f"{side} requires a source reference")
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
    elif row.diagnostics or type(row.amount_cents) is not int or not isinstance(raw, str) or not raw:
        raise ValueError(f"{side} {row.ref} requires a usable USD amount")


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


def _check_legacy_outcome(outcome: Outcome) -> Diagnostic | None:
    if not isinstance(outcome.disposition, str) or not outcome.disposition:
        raise ValueError("an outcome requires a disposition")
    if outcome.date_comparisons:
        raise ValueError("date comparisons require a wider export schema")
    left, right = outcome.left, outcome.right
    difference = outcome.pair_difference_cents
    if left is None and right is None:
        raise ValueError("an outcome requires a source row")
    missing = _linked_missing_amount(outcome) if outcome.diagnostics else None
    if missing is None:
        _integer(outcome.contribution_cents, "contribution_cents")
        if left is not None and right is not None:
            _integer(difference, "pair_difference_cents")
        elif difference is not None:
            raise ValueError("a one-sided outcome cannot have a pair difference")
    return missing


def _project_legacy(result: Reconciliation) -> dict:
    source_fields = (*result.key_fields, "amount", "currency")
    diagnostics = []
    has_incomplete_keys = False
    for outcome in result.outcomes:
        key = _key_values(outcome.txn_id, result.key_fields)
        missing = _check_legacy_outcome(outcome)
        for side, row in (("left", outcome.left), ("right", outcome.right)):
            if row is not None:
                _check_legacy_row(side, row, source_fields, key, missing)
                if _check_key(outcome, row, result.key_fields):
                    has_incomplete_keys = True
        if missing is not None:
            diagnostics.append(missing)

    if diagnostics or has_incomplete_keys:
        _check_source_rows(result, diagnostics)
    if diagnostics:
        return {"schema_version": 3, "key_fields": list(result.key_fields),
                "diagnostics": [diagnostic_record(issue) for issue in diagnostics]}
    if result.key_fields == ACCOUNT_REF_FIELDS:
        return {"schema_version": 2, "key_fields": list(result.key_fields)}
    return {"schema_version": 1}


class _DraftSheetWriter(WorksheetWriter):
    """The openpyxl 3.1.5 streaming writer with a known extent and a draft-owned XML file."""

    def __init__(self, sheet: WriteOnlyWorksheet, path: Path, dimension: str) -> None:
        self.dimension = SheetDimension(ref=dimension)
        super().__init__(sheet, str(path))

    def write_dimensions(self) -> None:
        # Read-only clients use this leading element to pad trailing blanks.
        self.xf.send(self.dimension.to_tree())

    def cleanup(self) -> None:
        # The default writer registers process-wide tempfiles. This part belongs
        # to the export draft, whose rollback also covers interrupted archiving.
        Path(self.out).unlink()


def _write_sheet(sheet: WriteOnlyWorksheet, table: SheetRows, count: int, part: Path) -> None:
    header = _header_cells(sheet, table)
    dimension = f"A1:{get_column_letter(len(header))}{count + 1}"
    with closing(_DraftSheetWriter(sheet, part, dimension)) as writer:
        sheet._writer = writer
        writer.write_top()
        try:
            sheet.append(header)
            written = 0
            for written, values in enumerate(table.rows, 1):
                if written > _MAX_DATA_ROWS:
                    raise ValueError(f"{table.title} exceeds the XLSX worksheet row limit")
                # Validate one row before handing it to the open XML stream.
                sheet.append([_cell(sheet, value) for value in values])
            if written != count:
                raise ValueError(f"{table.title} row count disagrees with its worksheet dimension")
            sheet.close()
        finally:
            # On failure unwind sheetData before closing the outer worksheet XML.
            if sheet._rows is not None:
                sheet._rows.close()


def _write_workbook(path: Path, result: Reconciliation, manifest: dict) -> None:
    plan = []
    for table in worksheets(result, manifest):
        count = table.count
        if manifest["schema_version"] != 4 and table.title == "Source rows":
            # Legacy coverage can be caller-supplied. Size the XML from the actual rows.
            count = sum((item.left is not None) + (item.right is not None) for item in result.outcomes)
        if max(count, table.count) > _MAX_DATA_ROWS:
            raise ValueError(f"{table.title} exceeds the XLSX worksheet row limit")
        if len(table.headers) > _MAX_COLUMNS:
            raise ValueError(f"{table.title} exceeds the XLSX worksheet column limit")
        plan.append((table, count))

    with closing(Workbook(write_only=True)) as book:
        for index, (table, count) in enumerate(plan, 1):
            _write_sheet(book.create_sheet(table.title), table, count, path.parent / f"sheet{index}.xml")
        # Workbook.save closes its ZIP only on success. Own the archive through
        # finalization so an I/O error releases its handle before draft rollback.
        with ZipFile(path, "w", ZIP_DEFLATED) as archive:
            book.properties.modified = datetime.now(UTC).replace(tzinfo=None)
            ExcelWriter(book, archive).write_data()


def write_export(result: Reconciliation, output_dir: str | Path, *, profile: str | None = None) -> None:
    """Publish reconciliation.xlsx and manifest.json under a new directory.

    Omitting profile retains the legacy formats (schemas 1–3). The keyword
    profile="full" selects schema 4 for every result, including empty ledgers.
    It requires both input digests, both ordered CSV headers and the date
    declaration. Even for header-only ledgers, this must be a list or tuple of
    distinct, exact names outside the active key, amount and currency. An empty
    list or tuple records that no dates were selected.

    The five sheets report USD coverage, signed outcome amounts and status,
    original source fields, diagnostics and per-outcome date comparisons.
    Source columns follow left header order then right-only names. The manifest
    records each side's headers and the metadata labels, prefixed with @ as
    needed. Unavailable values are blank cells and JSON null. Empty diagnostic
    text remains an empty JSON string. The workbook SHA-256 covers the finalized file.

    The parent must exist. An occupied name raises FileExistsError. Unknown
    profiles, inconsistent full results and unrepresentable data raise ValueError.
    """
    if profile is not None and profile != "full":
        raise ValueError(f"unknown export profile: {profile!r}")
    destination = Path(output_dir)
    with ExitStack() as rollback:
        def reserve_destination() -> None:
            destination.mkdir(mode=0o700)  # Only the caller that acquired the name may release it.
            rollback.callback(destination.rmdir)

        if profile is None:
            # Legacy callers reserve the output name before validating the result.
            reserve_destination()

        inputs = {}
        for side, digest in (
            ("left", result.left_input_sha256), ("right", result.right_input_sha256),
        ):
            if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise ValueError(f"{side} input requires a 64-character lowercase SHA-256 digest")
            inputs[side] = {"sha256": digest}

        if result.key_fields not in (TXN_ID_FIELDS, ACCOUNT_REF_FIELDS):
            raise ValueError(f"unsupported export key_fields: {result.key_fields!r}")

        schema = project_full(result) if profile == "full" else _project_legacy(result)
        if profile == "full":
            reserve_destination()
        draft = Path(mkdtemp(dir=destination.parent, prefix=".reconciliation-"))
        rollback.callback(rmtree, draft)
        workbook = draft / _WORKBOOK
        manifest = {
            **schema, "inputs": inputs, "workbook": {"filename": _WORKBOOK},
            "summary": _summary(result, include_coverage=schema["schema_version"] in (3, 4)),
        }
        _write_workbook(workbook, result, manifest)
        with workbook.open("rb") as stream:
            manifest["workbook"]["sha256"] = file_digest(stream, "sha256").hexdigest()
        with (draft / "manifest.json").open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(manifest, stream, indent=2)
            stream.write("\n")
        # On the local POSIX filesystem, replace our empty reservation with
        # the complete directory in one rename. Both files are closed.
        draft.replace(destination)
        rollback.pop_all()
