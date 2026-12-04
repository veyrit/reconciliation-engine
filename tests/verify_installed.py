"""Verify the installed Python API and both CLI entry points on contract Example 1."""

from contextlib import closing
from hashlib import sha256
from importlib import metadata
import json
import os
from pathlib import Path
import subprocess
import sys
import sysconfig
from tempfile import TemporaryDirectory

from openpyxl import load_workbook
import reconciliation


def require(condition, explanation):
    if not condition:
        raise RuntimeError(explanation)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def verify_artifacts(directory, left, right):
    workbook = directory / "reconciliation.xlsx"
    manifest_path = directory / "manifest.json"
    require(set(directory.iterdir()) == {workbook, manifest_path}, "Unexpected export files")
    manifest = json.loads(manifest_path.read_bytes())
    require(manifest["schema_version"] == 4, "Expected the default full schema")
    expected_hashes = {side: {"sha256": digest(path)}
                       for side, path in (("left", left), ("right", right))}
    require(manifest["inputs"] == expected_hashes, "Input SHA-256 mismatch")
    require(manifest["workbook"] == {"filename": workbook.name, "sha256": digest(workbook)},
            "Finalized workbook SHA-256 mismatch")
    expected = {"ledger_difference_cents": 678, "left_total_cents": 18015,
                "right_total_cents": 17337, "outcome_count": 4}
    with closing(load_workbook(workbook, read_only=False, data_only=False)) as book:
        sheet = book["Summary"]
        summary = dict(list(sheet.values)[1:])
        require(sheet["A1"].font.bold and sheet.freeze_panes == "A2", "Workbook header style missing")
        for label, value in expected.items():
            require(summary[label] == value and manifest["summary"][label] == value,
                    f"Example 1 mismatch for {label}")
        require(book["Source rows"].max_row == 7, "Expected six accounted source rows")


def run_cli(command, args, cwd, expected):
    env = dict(os.environ)
    for name in ("PYTHONPATH", "PYTHONHOME"):
        env.pop(name, None)
    env.update(PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1")
    process = subprocess.run([*command, *map(str, args)], cwd=cwd, env=env, text=True,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
    require(process.returncode == expected,
            f"{command[-1]} exited {process.returncode}, expected {expected}: {process.stdout[-1500:]}")


def main():
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python -I -B tests/verify_installed.py ABS_SYNTHETIC_FIXTURE_DIR")
    fixtures = Path(sys.argv[1]).resolve(strict=True)
    checkout = fixtures.parents[2]
    require(not Path.cwd().resolve().is_relative_to(checkout), "Run from outside the source checkout")
    purelib = Path(sysconfig.get_path("purelib")).resolve()
    installed = Path(reconciliation.__file__).resolve()
    dist = metadata.distribution("veyrit-reconciliation-engine")
    expected_module = Path(dist.locate_file("reconciliation/__init__.py")).resolve()
    require(installed == expected_module and installed.is_relative_to(purelib),
            f"Reconciliation import did not come from the installed distribution: {installed}")
    console = Path(sysconfig.get_path("scripts")) / "veyrit-reconcile"
    commands = ([str(console)], [sys.executable, "-I", "-B", "-m", "reconciliation.cli"])
    require(console.is_file(), "Installed console command missing")

    with TemporaryDirectory(prefix="veyrit-installed-") as temp:
        scratch = Path(temp)
        inputs = [scratch / f"{side}.csv" for side in ("left", "right")]
        originals = [(fixtures / f"example1_{side}.csv").read_bytes() for side in ("left", "right")]
        for path, data in zip(inputs, originals, strict=True):
            path.write_bytes(data)
        left, right = inputs
        result = reconciliation.reconcile_csv(left, right)
        require(result.ledger_difference_cents == 678 and len(result.outcomes) == 4,
                "Installed Python API failed the Example 1 hand check")
        for idx, command in enumerate(commands):
            run_cli(command, ["--help"], scratch, 0)
            output = scratch / f"export-{idx}"
            run_cli(command, [left, right, output], scratch, 0)
            verify_artifacts(output, left, right)
        command = commands[0]
        occupied = scratch / "export-0"
        original_outputs = {p.name: digest(p) for p in occupied.iterdir()}
        failed = scratch / "failed"
        initial_names = {p.name for p in scratch.iterdir()}
        run_cli(command, [left, right, failed, "--tolerance-cents", "-1"], scratch, 2)
        run_cli(command, [left, scratch / "missing.csv", failed], scratch, 3)
        run_cli(command, [left, right, occupied], scratch, 4)
        require({p.name for p in scratch.iterdir()} == initial_names, "Failure left unexpected files")
        require({p.name: digest(p) for p in occupied.iterdir()} == original_outputs,
                "Occupied output changed")
        require([p.read_bytes() for p in inputs] == originals, "Input bytes changed")
    print("Installed API and both CLI entry points passed: +678 cents, both inputs and XLSX SHA-256, exit codes 0/2/3/4.")


if __name__ == "__main__":
    main()
