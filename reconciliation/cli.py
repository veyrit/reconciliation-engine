"""Publish a reconciliation workbook and audit manifest from two CSV ledgers."""

import argparse
import sys
from collections.abc import Sequence

from . import reconcile_csv
from .core import ACCOUNT_REF_FIELDS, TXN_ID_FIELDS
from .csv_input import _validate_date_fields
from .export import write_export


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m reconciliation.cli", description=__doc__, allow_abbrev=False,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=("Exit codes\n"
                "  0  Published successfully, including differences or row exceptions, or showed help\n"
                "  2  Invalid arguments or configuration\n"
                "  3  Input read, decoding, CSV or header error\n"
                "  4  Export, representation or destination error"),
    )
    parser.add_argument("left", metavar="LEFT", help="Left UTF-8 CSV ledger")
    parser.add_argument("right", metavar="RIGHT", help="Right UTF-8 CSV ledger")
    parser.add_argument("output", metavar="OUTPUT", help="New output directory in an existing parent")
    parser.add_argument("--key-field", metavar="NAME", action="append",
                        help="Use txn_id (default), or repeat with account then ref for a composite key.")
    parser.add_argument("--date-field", metavar="NAME", action="append",
                        help='Compare this exact date header. Repeat in order. Use "" for an empty '
                             'header. The default is no date fields.')
    parser.add_argument("--tolerance-cents", metavar="N", type=int, default=0,
                        help="Inclusive USD tolerance in nonnegative whole cents (default %(default)s).")
    parser.add_argument("--profile", choices=("full", "legacy"), default="full",
                        help="Use full (default) for schema v4 or legacy for compatible schemas v1–3.")
    args = parser.parse_args(argv)

    key_fields = tuple(args.key_field or TXN_ID_FIELDS)
    if key_fields not in (TXN_ID_FIELDS, ACCOUNT_REF_FIELDS):
        parser.error(f"unsupported --key-field declaration {key_fields!r} (use txn_id or account then ref)")
    if args.tolerance_cents < 0:
        parser.error("--tolerance-cents must be a nonnegative integer")
    try:
        date_fields = _validate_date_fields(args.date_field or (), key_fields)
    except ValueError as error:
        parser.error(f"--date-field: {error}")

    try:
        result = reconcile_csv(
            args.left, args.right, key_fields=key_fields,
            date_fields=date_fields, tolerance_cents=args.tolerance_cents,
        )
    except (ValueError, OSError) as error:
        print(f"Input error: {error}", file=sys.stderr)
        return 3

    try:
        if args.profile == "legacy":
            write_export(result, args.output)
        else:
            write_export(result, args.output, profile="full")
    except (ValueError, OSError) as error:
        print(f"Cannot export to {args.output}: {error}", file=sys.stderr)
        return 4
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
