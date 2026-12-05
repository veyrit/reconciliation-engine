"""Check whether four specified reconciliation defects are caught by the existing tests."""
import argparse
import ast
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import traceback
import unittest


@dataclass(frozen=True)
class Case:
    name: str
    source: str
    test: str


CORE = "reconciliation/core.py"
CASES = (
    Case("signed-ledger-difference", CORE, "tests.test_example1.Example1Tests.test_contract"),
    Case("unknown-total", CORE, "tests.test_example3.Example3Tests.test_contract"),
    Case("inclusive-tolerance", CORE, "tests.test_slice_b.SliceBTests.test_example10_at_two_cents_and_swapped"),
    Case("labeled-input-hash", "reconciliation/__init__.py", "tests.test_input_hashes.InputHashTests.test_header_only_files_and_decoded_rows"),
)


def one(items, description):
    items = list(items)
    if len(items) != 1:
        raise RuntimeError(f"{description}: expected one match in the source, found {len(items)}")
    return items[0]


def mutate(case, original):
    """Replace one expression in the implementation. Other bytes stay identical."""
    tree = ast.parse(original)
    def method(name):
        return one((n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name), name)

    if case.name == "signed-ledger-difference":
        scope = method("ledger_difference_cents")
        node = one((n for n in ast.walk(scope) if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Sub)),
                   "signed ledger subtraction")
        replacement = "(" + ast.unparse(node.right) + ") - (" + ast.unparse(node.left) + ")"
    elif case.name == "unknown-total":
        scope = method("left_total_cents")
        branches = [part for n in ast.walk(scope) if isinstance(n, ast.IfExp) for part in (n.body, n.orelse)]
        branches.extend(n.value for n in ast.walk(scope) if isinstance(n, ast.Return))
        node = one((n for n in branches if isinstance(n, ast.Constant) and n.value is None),
                   "unavailable left total")
        replacement = "0"
    elif case.name == "inclusive-tolerance":
        def boundary(n):
            if not isinstance(n, ast.Compare):
                return False
            names = [x.id.lower() for x in ast.walk(n) if isinstance(x, ast.Name)]
            return any("toler" in x for x in names) and ("abs" in names or any(
                "differ" in x or x in {"d", "diff", "delta"} for x in names))
        node = one((n for n in ast.walk(tree) if boundary(n)), "amount tolerance boundary")
        # Positive (within) and inverse (outside) formulations both become exclusive.
        narrowed = {ast.LtE: ast.Lt, ast.GtE: ast.Gt, ast.Gt: ast.GtE, ast.Lt: ast.LtE}
        if any(type(op) not in narrowed for op in node.ops):
            raise RuntimeError("Unsupported tolerance comparison")
        revised = ast.Compare(node.left, [narrowed[type(op)]() for op in node.ops], node.comparators)
        replacement = ast.unparse(revised)
    else:
        scope = method("reconcile_csv")
        calls = [n for n in ast.walk(scope) if isinstance(n, ast.Call)]
        labeled = one((call for call in calls if {"left_input_sha256", "right_input_sha256"} <=
                       {k.arg for k in call.keywords}), "labeled input digests")
        values = {k.arg: k.value for k in labeled.keywords}
        node = values["left_input_sha256"]
        replacement = ast.unparse(values["right_input_sha256"])

    # AST columns count UTF-8 bytes. Preserve original line endings and source layout.
    lines = original.splitlines(keepends=True)
    start = sum(map(len, lines[:node.lineno - 1])) + node.col_offset
    end = sum(map(len, lines[:node.end_lineno - 1])) + node.end_col_offset
    changed = original[:start] + replacement.encode("utf-8") + original[end:]
    if changed == original:
        raise RuntimeError("The mutation left the source unchanged")
    compile(changed, case.source, "exec")
    return changed, {"line": node.lineno, "before": original[start:end].decode("utf-8"), "after": replacement}


def observed(case, root):
    """Exercise the public API independently of the permanent test and give exact expected values."""
    from reconciliation import reconcile_csv

    fixtures = root / "tests/fixtures/synthetic"
    example = "example3" if case.name == "unknown-total" else "example1"
    left, right = [fixtures / f"{example}_{side}.csv" for side in ("left", "right")]
    if case.name == "inclusive-tolerance":
        with TemporaryDirectory() as temp:
            left, right = [Path(temp) / name for name in ("left.csv", "right.csv")]
            header = b"txn_id,amount,currency\n"
            left.write_bytes(header + b"A,10.00,USD\nB,10.00,USD\nC,10.00,USD\n")
            right.write_bytes(header + b"A,10.02,USD\nB,9.99,USD\nC,10.03,USD\n")
            out = reconcile_csv(left, right, tolerance_cents=2)
            by_key = {o.txn_id: o for o in out.outcomes}
            values = [[by_key[k].pair_difference_cents, by_key[k].amount_status] for k in "ABC"]
            clean = [[-2, "within tolerance"], [1, "within tolerance"], [-3, "outside tolerance"]]
            return values, clean, [[-2, "outside tolerance"], *clean[1:]]
    out = reconcile_csv(left, right)
    if case.name == "signed-ledger-difference":
        return out.ledger_difference_cents, 678, -678
    if case.name == "unknown-total":
        return [out.left_known_subtotal_cents, out.left_total_cents], [1250, None], [1250, 0]
    left_hash, right_hash = [sha256(p.read_bytes()).hexdigest() for p in (left, right)]
    if left_hash == right_hash:
        raise RuntimeError("Distinct input digests are required")
    return [out.left_input_sha256, out.right_input_sha256], [left_hash, right_hash], [right_hash, right_hash]


class AssertionResult(unittest.TestResult):
    """Retain only real assertions raised by the selected permanent test or its helpers."""
    def __init__(self, root):
        super().__init__()
        self.root = root
        self.details = []

    def note(self, test, err):
        frames = [f for f in traceback.extract_tb(err[2]) if Path(f.filename).is_relative_to(self.root)]
        if not (issubclass(err[0], AssertionError) and frames
                and Path(frames[-1].filename).is_relative_to(self.root / "tests")):
            raise RuntimeError("The failure did not originate in a permanent test assertion")
        frame = frames[-1]
        self.details.append((test.id(), f"{Path(frame.filename).relative_to(self.root)}:{frame.lineno}: "
                             + str(err[1])[:450]))

    def addFailure(self, test, err):
        self.note(test, err)
        super().addFailure(test, err)

    def addSubTest(self, test, subtest, err):
        if err and issubclass(err[0], AssertionError):
            self.note(test, err)
        super().addSubTest(test, subtest, err)


def run_worker(case, mode):
    # Executed in a new interpreter, using only the selected disposable project copy.
    root = Path.cwd().resolve()
    sys.path.insert(0, str(root))
    import reconciliation
    import reconciliation.core
    for mod in (reconciliation, reconciliation.core):
        if not Path(mod.__file__).resolve().is_relative_to(root / "reconciliation"):
            raise RuntimeError("Production code was imported from outside the private copy")
    actual, clean, broken = observed(case, root)
    if clean == broken or actual != (broken if mode == "mutant" else clean):
        raise RuntimeError(f"{case.name}: incorrect public-API witness for {mode}: {actual!r}")
    suite = unittest.defaultTestLoader.loadTestsFromName(case.test)
    result = AssertionResult(root)
    suite.run(result)
    if (result.testsRun != 1 or result.errors or result.skipped or result.expectedFailures
            or result.unexpectedSuccesses):
        raise RuntimeError(f"Targeted unittest did not execute cleanly: {result.errors!s}")
    if mode == "mutant":
        if not result.failures or len(result.failures) != len(result.details) or any(
                owner != case.test for owner, _ in result.details):
            raise RuntimeError(f"Expected {case.test} to kill {case.name} with an assertion")
    elif not result.wasSuccessful():
        raise RuntimeError(f"Unmodified control failed: {result.failures!s}")
    print(json.dumps({"witness": actual, "failure": result.details[0][1] if result.details else None}))


def run_case(case, root):
    def worker(mode):
        proc = subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).resolve()),
                               "--worker", case.name, mode], cwd=root, text=True,
                              capture_output=True, timeout=120)
        if proc.returncode:
            raise RuntimeError(f"{case.name}, {mode} held:\n{proc.stderr[-3000:]}")
        return json.loads(proc.stdout)

    source = root / case.source
    original = source.read_bytes()
    changed, edit = mutate(case, original)
    before = worker("clean")
    try:
        source.write_bytes(changed)
        killed = worker("mutant")
    finally:
        source.write_bytes(original)
    after = worker("clean")
    if before != after or original != source.read_bytes():
        raise RuntimeError(f"Restoration failed for {case.name}")
    return {"name": case.name, "test": case.test, "source": case.source, "edit": edit,
            "original_sha256": sha256(original).hexdigest(), "mutant_sha256": sha256(changed).hexdigest(),
            "clean_before": "PASS", "mutant": "KILLED", "clean_after": "PASS",
            "failure": killed["failure"], "witness": {"clean": before["witness"], "mutant": killed["witness"]}}


def snapshot(root):
    names = subprocess.check_output(["git", "ls-files", "-z", "--", "reconciliation", "tests"], cwd=root)
    files = {}
    for name in names.decode().split("\0"):
        if not name:
            continue
        path = root / name
        if path.resolve() != path or not path.is_file():
            raise RuntimeError(f"Expected a tracked regular project file: {name}")
        files[name] = path.read_bytes()
    if not files:
        raise RuntimeError("No tracked source and test files found")
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", type=Path, help="write a new JSON evidence file after all checks pass")
    parser.add_argument("--worker", nargs=2, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        name, mode = args.worker
        if mode not in ("clean", "mutant"):
            parser.error("Unknown control")
        run_worker(one((c for c in CASES if c.name == name), name), mode)
        return
    root = Path(__file__).resolve().parents[1]
    files = snapshot(root)
    cases = []
    for case in CASES:
        with TemporaryDirectory(prefix="veyrit-mutation-") as tmp:
            copy = Path(tmp).resolve()
            for name, data in files.items():
                path = copy / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
            case_report = run_case(case, copy)
            if any((copy / name).read_bytes() != data for name, data in files.items()):
                raise RuntimeError("A tracked source, fixture or test changed in the restored control")
        cases.append(case_report)
        print(f"{case.name}: clean PASS, mutant KILLED, restored PASS ({case.test})", flush=True)
    if snapshot(root) != files:
        raise RuntimeError("Original tracked sources, fixtures or tests changed while the gate ran")
    receipt = {"schema_version": 1, "status": "PASS", "cases": cases}
    if args.receipt:
        with args.receipt.open("x", encoding="utf-8") as out:
            json.dump(receipt, out, indent=2, sort_keys=True)
            out.write("\n")
    else:
        print(json.dumps(receipt, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
