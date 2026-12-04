"""Benchmark the public reconciliation CLI on Linux with two deterministic synthetic CSVs.

Example from a checkout containing this benchmark, using a new scratch directory:

    work=$(mktemp -d)
    .venv/bin/python -B benchmarks/throughput_100k.py generate "$work/ledgers" 100000
    .venv/bin/python -B benchmarks/throughput_100k.py trial . "$work/ledgers" "$work/export" "$work/metrics.json"
    .venv/bin/python -B benchmarks/throughput_100k.py verify "$work/ledgers" "$work/export" "$work/proof.json"

To measure the baseline, pass a checkout of the recorded Step 66 commit to trial. Use distinct
paths for every run. Compare two verified runs with the compare BASE_PROOF OTHER_PROOF command.
Use an isolated repo .venv with openpyxl. Only trial times the CLI. Each trial
needs a new export path with an existing parent. Save metrics and proof before
removing its two synthetic artifacts. N is a positive multiple of 100.
"""
import argparse
import csv
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic_ns
from xml.parsers import expat
from zipfile import ZipFile

SEED = 671903
LEFT = ("account", "ref", "amount", "currency", "posted_on", "memo")
RIGHT = ("posted_on", "currency", "batch", "ref", "amount", "account")
SHEETS = {
    "Summary": ("metric", "value"),
    "Outcomes": ("account", "ref", "disposition", "left_ref", "right_ref", "pair_difference_cents",
                 "contribution_cents", "amount_status"),
    "Source rows": ("side", "source_ref", *LEFT, "batch"),
    "Diagnostics": ("side", "source_ref", "field", "raw_value", "reason"),
    "Date comparisons": ("left_ref", "right_ref", "field", "equal"),
}
OPTIONS = ("--key-field", "account", "--key-field", "ref", "--tolerance-cents", "2",
           "--date-field", "posted_on")


def check(ok, message):
    if not ok:
        raise ValueError(message)


def encoded(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def same(actual, expected, label):
    if encoded(actual) != encoded(expected):
        raise ValueError(f"{label}: expected {expected!r}, got {actual!r}")


def file_sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def record(stream, obj):
    stream.update(encoded(obj) + b"\n")


def save(path, obj):
    with path.open("x", encoding="utf-8") as out:
        json.dump(obj, out, indent=2, sort_keys=True)
        out.write("\n")


def workload(n):
    check(n >= 100 and n % 100 == 0, "rows per side must be a positive multiple of 100")
    return {"fixture_version": 1, "seed": SEED, "rows_per_side": n, "options": list(OPTIONS)}


def fixture_info(data):
    spec = json.loads((data / "workload.json").read_bytes())
    expected = workload(spec["rows_per_side"])
    expected["input_sha256"] = {side: file_sha(data / f"{side}.csv") for side in ("left", "right")}
    same(spec, expected, "workload descriptor and fixture byte hashes")
    return expected


def cents(i, side):
    k = i % 100
    value = (SEED + i * 7919) % 1_000_003
    if i % 10 == 9:
        value = -value
    if k == 10:
        value = 0
    if side == "left" and k == 1:
        return None
    if side == "right":
        if k in (3, 13, 23, 33):
            value += 3
        elif k in (4, 14, 24, 34, 44, 54):
            value -= 2
    return value


def key(i, side):
    k = i % 100
    group = i - 1 if k == 7 else i
    account = f"AC-{(group * 17 + SEED) % 131:03d}"
    ref = f"INV-{group:08d}"
    if k == 0 and side == "right":
        ref = f"BANK-{i:08d}"
    if k == 8 and side == "left":
        ref = "  "
    return account, ref


def fields(i, side):
    account, ref = key(i, side)
    money = cents(i, side)
    raw = "" if money is None else f"{'-' if money < 0 else ''}{abs(money) // 100}.{abs(money) % 100:02d}"
    day = f"2026-09-{1 + (i % 27):02d}"
    if side == "left" and i % 100 == 2:
        day = "2026-04-31"
    if side == "right" and i % 100 == 5:
        day = "2026-10-01"
    result = dict(account=account, ref=ref, amount=raw, currency="USD", posted_on=day)
    if side == "left":
        result["memo"] = ("=1+1", "#N/A", " review ", "fee, local", "transfer")[i % 5]
    else:
        result["batch"] = f"{(i // 100) % 1000:04d}"
    return result


def generate(data, n):
    spec = workload(n)
    data.mkdir(parents=True, exist_ok=True)
    targets = [data / name for name in ("left.csv", "right.csv", "workload.json")]
    check(not any(os.path.lexists(p) for p in targets), "fixture paths must be new")
    for side, names in (("left", LEFT), ("right", RIGHT)):
        with (data / f"{side}.csv").open("x", encoding="utf-8", newline="") as out:
            writer = csv.DictWriter(out, names, lineterminator="\n" if side == "left" else "\r\n")
            writer.writeheader()
            for i in (range(n) if side == "left" else reversed(range(n))):
                writer.writerow(fields(i, side))
    spec["input_sha256"] = {side: file_sha(data / f"{side}.csv") for side in ("left", "right")}
    save(data / "workload.json", spec)


def trial(checkout, data, output, metrics):
    spec = fixture_info(data)
    n = spec["rows_per_side"]
    check(sys.platform.startswith("linux") and hasattr(os, "wait4"), "Linux wait4 is required for peak RSS")
    check(not os.path.lexists(metrics) and not os.path.lexists(output), "trial requires new metrics and export paths")
    data = data.resolve()
    env = dict(os.environ, PYTHONHASHSEED="0", PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1")
    for name in ("PYTHONPATH", "PYTHONHOME", "PYTHONOPTIMIZE", "PYTHONSAFEPATH", "PYTHONINSPECT"):
        env.pop(name, None)
    cmd = [sys.executable, "-B", "-s", "-m", "reconciliation.cli", data / "left.csv", data / "right.csv",
           output.resolve(), *OPTIONS]
    print(f"Timing a fresh CLI process over {n:,} left and {n:,} right rows.", flush=True)
    started = datetime.now(timezone.utc).isoformat()
    start = monotonic_ns()
    with subprocess.Popen(cmd, cwd=checkout, env=env, stdin=subprocess.DEVNULL) as child:
        try:
            _, status, usage = os.wait4(child.pid, 0)
        except BaseException:
            child.kill()
            child.wait()
            raise
        elapsed = (monotonic_ns() - start) / 1_000_000_000
        finished = datetime.now(timezone.utc).isoformat()
        child.returncode = os.waitstatus_to_exitcode(status)
        check(child.returncode == 0, f"measured CLI exited {child.returncode}; no result recorded")
    check(usage.ru_maxrss > 0 and elapsed > 0, "invalid resource observation")
    result = dict(rows_per_side=n, input_rows_total=2*n, wall_seconds=elapsed, peak_rss_kib=usage.ru_maxrss,
                  input_rows_per_second=2*n/elapsed, started_utc=started, finished_utc=finished)
    save(metrics, result)
    print(f"{elapsed:.3f} s, {usage.ru_maxrss:,} KiB peak RSS, {2*n/elapsed:,.1f} input rows/s", flush=True)


def index_for(ref, side, n):
    prefix = "L" if side == "left" else "R"
    check(isinstance(ref, str) and ref.startswith(prefix) and ref[1:].isascii() and ref[1:].isdigit(),
          f"bad {side} source reference {ref!r}")
    number = int(ref[1:])
    check(1 <= number <= n and ref == f"{prefix}{number}", f"out-of-range source reference {ref!r}")
    return number - 1 if side == "left" else n - number


def summary(n):
    left = sum(cents(i, "left") or 0 for i in range(n))
    right = sum(cents(i, "right") for i in range(n))
    return dict(currency="USD", tolerance_cents=2, outcome_count=n + 4*(n//100),
                left_row_count=n, right_row_count=n, left_usable_row_count=n-n//100, right_usable_row_count=n,
                left_known_subtotal_cents=left, right_known_subtotal_cents=right,
                left_total_cents=None, right_total_cents=right, ledger_difference_cents=None)


def expected_outcome(left, right, n):
    side = "left" if left is not None else "right"
    i = index_for(left if left is not None else right, side, n)
    k = i % 100
    a, b = cents(i, "left"), cents(i, "right")
    quarantine = k in (0, 6, 7, 8)
    if quarantine:
        check((left is None) != (right is None), f"quarantine source must be unpaired for record {i}")
        if k in (6, 7):
            disp = "Quarantine, duplicate key on both sides (2 left, 2 right)"
        elif k == 8 and side == "left":
            disp = "Quarantine, missing ref"
        else:
            disp = "Quarantine, missing right counterpart" if side == "left" else "Quarantine, missing left counterpart"
        delta = status = date_equal = None
        contribution = a if side == "left" else -b
    else:
        check((left, right) == (f"L{i+1}", f"R{n-i}"), f"wrong paired references for record {i}")
        delta = None if a is None else a - b
        status = None if delta is None else ("equal" if delta == 0 else
                                              ("within tolerance" if abs(delta) <= 2 else "outside tolerance"))
        disp = ("Linked exception, missing left amount" if k == 1 else "Linked exception" if k == 2 else
                "Paired, equal amounts" if delta == 0 else "Paired, changed amount")
        date_equal = None if k == 2 else k != 5
        contribution = delta
    return dict(key=list(key(i, side)), disposition=disp, left_ref=left, right_ref=right,
                pair_difference_cents=delta, contribution_cents=contribution,
                amount_status=status, date_comparisons={"posted_on": date_equal})


class Coverage:
    """Two compact bitmaps prove exact row coverage without retaining outcome objects."""
    def __init__(self, n):
        self.n = n
        self.seen = {side: bytearray(n) for side in ("left", "right")}

    def mark(self, left, right):
        for side, ref in (("left", left), ("right", right)):
            if ref is not None:
                i = index_for(ref, side, self.n)
                check(not self.seen[side][i], f"repeated source reference {ref}")
                self.seen[side][i] = 1

    def finish(self):
        check(all(0 not in marks for marks in self.seen.values()), "incomplete source coverage")


def diagnostic(obj, n, seen):
    side, ref = obj["side"], obj["source_ref"]
    i = index_for(ref, side, n)
    check(side == "left" and i % 100 in (1, 2) and not seen[i], f"unexpected or repeated diagnostic at {ref}")
    seen[i] = 1
    field, value, reason = ("amount", "", "missing amount") if i % 100 == 1 else ("posted_on", "2026-04-31", "invalid date")
    same(obj, dict(side="left", source_ref=ref, field=field, raw_value=value, reason=reason), f"diagnostic at {ref}")


END_ARRAY = object()


class JSONStream:
    """Read one object or array element at a time from the manifest's top-level object."""
    def __init__(self, source):
        self.source = source
        self.decoder = json.JSONDecoder(object_pairs_hook=self.unique)
        self.data = ""
        self.pos = 0
        self.eof = False

    @staticmethod
    def unique(pairs):
        result = dict(pairs)
        check(len(result) == len(pairs), "duplicate manifest member")
        return result

    def fill(self):
        chunk = self.source.read(65536)
        self.data = self.data[self.pos:] + chunk
        self.pos = 0
        self.eof = not chunk

    def peek(self):
        while True:
            while self.pos < len(self.data) and self.data[self.pos] in " \t\r\n":
                self.pos += 1
            if self.pos < len(self.data) or self.eof:
                return self.data[self.pos:self.pos+1]
            self.fill()

    def token(self, expected):
        check(self.peek() == expected, f"manifest expected token {expected!r}")
        self.pos += 1

    def item(self):
        self.peek()
        while True:
            try:
                result, end = self.decoder.raw_decode(self.data, self.pos)
            except json.JSONDecodeError:
                if self.eof or len(self.data) - self.pos > 1_000_000:
                    raise
            else:
                if end < len(self.data) or self.eof:
                    self.pos = end
                    return result
            self.fill()

    def entries(self):
        self.token("{")
        names = set()
        while self.peek() != "}":
            if names:
                self.token(",")
            name = self.item()
            check(isinstance(name, str) and name not in names, "invalid or duplicate top-level manifest member")
            names.add(name)
            self.token(":")
            if name in ("outcomes", "diagnostics"):
                self.token("[")
                first = True
                while self.peek() != "]":
                    if not first:
                        self.token(",")
                    first = False
                    yield name, self.item()
                self.token("]")
                yield name, END_ARRAY
            else:
                yield name, self.item()
        self.token("}")
        check(not self.peek(), "extra content after manifest")


def manifest_proof(path, n, input_hashes, workbook_hash, sums):
    expected = {
        "schema_version": 4, "key_fields": ["account", "ref"], "date_fields": ["posted_on"],
        "source_headers": {"left": list(LEFT), "right": list(RIGHT)},
        "source_metadata_columns": {"side": "side", "source_ref": "source_ref"},
        "inputs": {k: {"sha256": v} for k, v in input_hashes.items()}, "summary": sums,
        "workbook": {"filename": "reconciliation.xlsx", "sha256": workbook_hash},
    }
    parts, arrays = {}, {kind: hashlib.sha256() for kind in ("outcomes", "diagnostics")}
    counts = dict.fromkeys(arrays, 0)
    covered, diagnosed = Coverage(n), bytearray(n)
    with path.open(encoding="utf-8") as source:
        for name, obj in JSONStream(source).entries():
            if name in arrays:
                if obj is END_ARRAY:
                    parts[name] = [counts[name], arrays[name].hexdigest()]
                    continue
                if name == "outcomes":
                    left, right = obj["left_ref"], obj["right_ref"]
                    covered.mark(left, right)
                    same(obj, expected_outcome(left, right, n), f"manifest outcome {left}/{right}")
                else:
                    diagnostic(obj, n, diagnosed)
                counts[name] += 1
                record(arrays[name], obj)
            else:
                check(name in expected, f"unexpected manifest member {name}")
                same(obj, expected[name], f"manifest {name}")
                # Every run hashes its final XLSX independently. Only that per-build value varies.
                parts[name] = dict(obj, sha256="<verified workbook SHA-256>") if name == "workbook" else obj
    check(parts.keys() == expected.keys() | arrays.keys(), "missing manifest members")
    covered.finish()
    check(counts == {"outcomes": sums["outcome_count"], "diagnostics": 2*(n//100)}, "manifest array counts")
    return hashlib.sha256(encoded(parts)).hexdigest()


def layout_fingerprint(archive, path):
    """Capture worksheet layout before and after sheetData with bounded memory."""
    digest = hashlib.sha256()
    parser = expat.ParserCreate(namespace_separator=" ")
    inside_rows = False
    def start(name, attrs):
        nonlocal inside_rows
        if inside_rows:
            return
        if name.rsplit(" ", 1)[-1] == "sheetData":
            inside_rows = True
        else:
            record(digest, ["start", name, attrs])
    def end(name):
        nonlocal inside_rows
        if name.rsplit(" ", 1)[-1] == "sheetData":
            inside_rows = False
        elif not inside_rows:
            record(digest, ["end", name])
    def chars(text):
        if not inside_rows and text.strip():
            record(digest, ["text", text])
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = chars
    with archive.open(path) as stream:
        parser.ParseFile(stream)
    return digest.hexdigest()


def style_signature(book, style_id):
    from openpyxl.styles.numbers import BUILTIN_FORMATS, BUILTIN_FORMATS_MAX_SIZE
    from openpyxl.xml.functions import tostring
    style = book._cell_styles[style_id]  # openpyxl 3.1.5 has no public style-ID resolver for read-only sheets
    parts = [book._fonts[style.fontId], book._fills[style.fillId], book._borders[style.borderId],
             book._alignments[style.alignmentId], book._protections[style.protectionId]]
    fmt = BUILTIN_FORMATS.get(style.numFmtId)
    if style.numFmtId >= BUILTIN_FORMATS_MAX_SIZE:
        fmt = book._number_formats[style.numFmtId - BUILTIN_FORMATS_MAX_SIZE]
    return [fmt, style.pivotButton, style.quotePrefix, *(tostring(x.to_tree()).decode() for x in parts)]


def workbook_proof(path, n, sums):
    from openpyxl import load_workbook
    tabs = {}
    styles, signatures = {}, []
    with closing(load_workbook(path, read_only=True, data_only=False)) as book, ZipFile(path) as archive:
        same(sorted(book.sheetnames), sorted(SHEETS), "schema v4 worksheet inventory")
        for ws in book.worksheets:
            name = ws.title
            names = SHEETS[name]
            digest = hashlib.sha256()
            diagnosed = bytearray(n)
            covered = Coverage(n)
            metrics = {}
            count = 0
            for rownum, row in enumerate(ws.iter_rows()):
                values = [cell.value for cell in row]
                check(len(values) == len(names), f"{name} row {rownum+1}: wrong worksheet width")
                cell_types, cell_styles = [], []
                for cell in row:
                    value = cell.value
                    kind = {str: "s", int: "n", bool: "b", type(None): "-"}.get(type(value))
                    check(kind is not None and (value is None or cell.data_type == kind),
                          f"{name} row {rownum+1}: unexpected cell type {cell.data_type!r}")
                    cell_types.append(kind)
                    idx = getattr(cell, "_style_id", 0)
                    if idx not in styles:
                        signature = style_signature(book, idx)
                        if signature not in signatures:
                            signatures.append(signature)
                        styles[idx] = signatures.index(signature)
                    cell_styles.append(styles[idx])
                record(digest, [values, "".join(cell_types), cell_styles])
                if rownum == 0:
                    same(values, names, f"{name} headers")
                    continue
                count += 1
                if name == "Summary":
                    check(values[0] not in metrics, "duplicate summary metric")
                    metrics[values[0]] = values[1]
                elif name == "Source rows":
                    side, ref = values[:2]
                    check(side in ("left", "right"), "unknown source side")
                    i = index_for(ref, side, n)
                    covered.mark(ref if side == "left" else None, ref if side == "right" else None)
                    source = fields(i, side)
                    same(values[2:], [source.get(col) or None for col in names[2:]], f"raw fields at {ref}")
                elif name == "Diagnostics":
                    obj = dict(zip(names, values, strict=True))
                    if obj["raw_value"] is None:
                        obj["raw_value"] = ""
                    diagnostic(obj, n, diagnosed)
                elif name == "Outcomes":
                    left, right = values[3:5]
                    covered.mark(left, right)
                    obj = expected_outcome(left, right, n)
                    same(values, [*obj["key"], *(obj[k] for k in names[2:])], f"worksheet outcome {left}/{right}")
                else:  # Date comparisons
                    left, right, _, _ = values
                    covered.mark(left, right)
                    obj = expected_outcome(left, right, n)
                    same(values, [left, right, "posted_on", obj["date_comparisons"]["posted_on"]],
                         f"date comparison at {left}/{right}")
            if name == "Summary":
                same(metrics, sums, "workbook summary")
                expected_count = len(sums)
            elif name == "Diagnostics":
                expected_count = 2*(n//100)
            else:
                covered.finish()
                expected_count = 2*n if name == "Source rows" else sums["outcome_count"]
            check(count == expected_count, f"{name}: expected {expected_count} data rows, found {count}")
            layout = layout_fingerprint(archive, ws._worksheet_path)
            tabs[name] = {"data_rows": count, "content": digest.hexdigest(), "layout": layout}
        return hashlib.sha256(encoded([book.sheetnames, tabs, signatures])).hexdigest()


def verify(data, output, proof):
    spec = fixture_info(data)
    n = spec["rows_per_side"]
    check(set(p.name for p in output.iterdir()) == {"reconciliation.xlsx", "manifest.json"},
          "unexpected export inventory")
    wb, manifest = output / "reconciliation.xlsx", output / "manifest.json"
    sums = summary(n)
    inputs = spec["input_sha256"]
    wb_sha = file_sha(wb)
    m = manifest_proof(manifest, n, inputs, wb_sha, sums)
    w = workbook_proof(wb, n, sums)
    save(proof, dict(workload=spec, input_sha256=inputs, summary=sums,
                     workbook_sha256=wb_sha, manifest_sha256=file_sha(manifest),
                     manifest_semantic_sha256=m, workbook_semantic_sha256=w))
    print(f"Verified {n:,} rows per side, {sums['outcome_count']:,} outcomes, five sheets and three labeled hashes.")


def compare(first, second):
    def stable(path):
        obj = json.loads(path.read_bytes())
        for name in ("workbook_sha256", "manifest_sha256"):
            del obj[name]
        return obj
    same(stable(first), stable(second), "benchmark semantic proofs")
    print("The two verified exports agree in data, types, styles, layout and manifest contents.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="action", required=True)
    for name, params in (("generate", ("data", "n")), ("trial", ("checkout", "data", "output", "metrics")),
                         ("verify", ("data", "output", "proof")), ("compare", ("first", "second"))):
        command = commands.add_parser(name)
        for arg in params:
            command.add_argument(arg, type=int if arg == "n" else Path)
    args = vars(parser.parse_args())
    action = args.pop("action")
    {"generate": generate, "trial": trial, "verify": verify, "compare": compare}[action](**args)


if __name__ == "__main__":
    main()
