# Veyrit Reconciliation Engine

Two ledgers can balance while individual transactions disagree. Veyrit reads two local UTF-8 CSV ledgers without modifying them, pairs entries by key, and compares their USD amounts. A completed reconciliation accounts for each source row exactly once on its own side, including rows with missing or ambiguous counterparts.

## Install from the checkout


From the repository root on Linux, use Bash and CPython 3.13 with the `venv` module and pip (`ensurepip` or a system `pip3` with `--python` support). The script creates or reuses this checkout’s `.venv` and installs the hash-locked dependencies and local distribution. A fresh install needs access to the dependency wheels.

```bash
bash scripts/setup.sh
```


## Reconcile the synthetic ledgers


```bash
run_dir=$(mktemp -d)
.venv/bin/veyrit-reconcile tests/fixtures/synthetic/example1_left.csv \
  tests/fixtures/synthetic/example1_right.csv "$run_dir/export"
printf 'Export directory: %s\n' "$run_dir/export"
```

The four outcomes cover three source rows on each side. Left minus right is **+678 cents** (18015 − 17337). Open the styled `reconciliation.xlsx` and its `manifest.json` in the printed directory. The output’s parent must exist and the output name must be unused.


| Exit code | Meaning |
|---:|---|
| `0` | Export completed, including runs with differences or row exceptions. Help also returns `0`. |
| `2` | Invalid arguments or configuration. |
| `3` | Input read or validation error. |
| `4` | Export error, including an occupied destination or a value the workbook cannot represent. |

## Python API

The installed `veyrit-reconcile` command calls `reconcile_csv` and defaults to full schema v4. Python callers must request `profile="full"` for v4. Calling `write_export(result, dest)` without a profile uses a legacy schema (v1–v3) for compatible results, as does `--profile legacy` on the CLI.


```bash
.venv/bin/python -I - <<'PYTHON'
from pathlib import Path
from tempfile import TemporaryDirectory
from reconciliation import reconcile_csv
from reconciliation.export import write_export

fixtures = Path("tests/fixtures/synthetic")
result = reconcile_csv(fixtures / "example1_left.csv", fixtures / "example1_right.csv")
print(f"{len(result.outcomes)} outcomes, signed difference {result.ledger_difference_cents:+d} cents")
with TemporaryDirectory() as temp:
    write_export(result, Path(temp) / "export", profile="full")
PYTHON
```


## Comparison rules

Header names must be unique within each CSV. The reader looks up `amount`, `currency`, the chosen key and any declared dates by name. Missing required headers, malformed CSV and invalid UTF-8 produce file-level errors identifying the affected input.

- **`txn_id`** is the default key. A repeated complete ID within either ledger fails input validation.
- **`(account, ref)`** is the other supported key. Select this ordered tuple with `--key-field account --key-field ref`. The keys `("A|B", "C")` and `("A", "B|C")` stay distinct. If either side repeats a complete tuple, all rows with that key on both sides go into quarantine.

An empty or all-ASCII-space key component puts its row in quarantine individually. Other key text retains its surrounding spaces. A unique key on only one side is quarantined with a missing-counterpart reason.

Only the literal currency code `USD` qualifies. Amounts use ASCII digits with an optional leading minus and an optional decimal point followed by one or two digits. The engine preserves the text and computes in exact integer cents without rounding or conversion. An empty amount is unknown, `0.00` is a usable zero, and `1.230` has excess precision. If the amount or currency is unusable on either side, the unique pair stays linked with field diagnostics and an unavailable pair difference.

`--tolerance-cents N` accepts nonnegative whole cents and defaults to zero. For a priced pair, `d = left - right` in cents. Zero is equal, `0 < abs(d) <= N` is within tolerance, and larger magnitudes are outside tolerance. The full signed difference counts in each case.

Dates are opt-in. Repeat `--date-field NAME` to compare `YYYY-MM-DD` calendar dates. An invalid date on a unique pair leaves the rows linked for review. The date comparison is unavailable and the engine still compares two usable amounts. [Comparison contract and worked examples](docs/reconciliation-contract.md)

## Review the full export

In `reconciliation.xlsx`, **Summary** shows each ledger’s known USD subtotal and coverage (usable rows out of all rows). Usable amounts count even in quarantine. With partial coverage, that ledger’s full total and the net difference are unavailable, shown as blank cells in the workbook, `null` in JSON and `None` in Python. A zero net means both complete totals balance.

On **Outcomes**, follow `TX-102` to `L2` and `R2` in **Source rows** to check the original amounts. The one-sided `TX-103` contributes its left amount and has a blank pair difference. **Diagnostics** records field issues with their row references and raw values. **Date comparisons** gives each declared date’s result. [Synthetic walkthrough](docs/walkthrough.md)

`manifest.json` records the same summary, outcomes and diagnostics, along with the ordered input headers, key and date fields, and tolerance. Recompute SHA-256 on each original CSV and the finalized workbook to check all three files against the manifest. Reordering input rows or columns, or rebuilding the workbook, can change hashes while preserving matches and amounts.

## Architecture

[![The CLI calls the Python API to hash and compare both CSVs, then passes the result to the exporter for the workbook and manifest.](docs/architecture.svg)](docs/architecture.svg)

Parsing and matching hold both ledgers in memory. The exporter builds the manifest from the retained outcomes and appends worksheet rows using openpyxl’s write-only mode. The shared **Source rows** sheet fits at most 1,048,575 combined input rows after its header. Exported integers must fit in 15 decimal digits. [Diagram generator](scripts/generate_architecture.py)

## Verification

Run the test suite, then check the installed API and CLI from outside the checkout. The second check reopens the synthetic export and verifies its totals and file digests.


```bash
.venv/bin/python -B -m unittest discover -v
repo=$(pwd -P)
(cd / && "$repo/.venv/bin/python" -I -B "$repo/tests/verify_installed.py" "$repo/tests/fixtures/synthetic")
```


At commit `ac632062ef5378dd0dae3bf6e663c08dcdc10822`, both GitHub push workflows passed. [Python 3.13 tests](https://github.com/veyrit/reconciliation-engine/actions/runs/47510885596/attempts/1) · [Secret scan](https://github.com/veyrit/reconciliation-engine/actions/runs/47510885600/attempts/1)

A fresh clone on Lenovo Debian 13 passed all 163 tests and caught the same four deliberate mutations as Huawei. The clean and restored controls passed. The installed API and CLI both reproduced Example 1’s **+678 cents**. The two machines built identical 1.0.0 wheels (SHA-256 `c990bdacfba5d190e41272d2c6f76484a2701be40acf8b17901f1dd0568532f4`).

## Measured performance


The Huawei comparison used the full schema v4 CLI with **100,000 synthetic rows per side** (200,000 input rows). The table uses three fresh CLI processes per writer and reports the medians. Throughput counts both inputs.

| Writer | Elapsed seconds | Combined input rows/s | Peak CLI RSS (MiB) |
|---|---:|---:|---:|
| Baseline | 65.203 | 3,067.3 | 1,197.4 |
| Adopted write-only writer | 57.883 | 3,455.3 | 378.3 |

Timing covered CLI startup through completed export. Fixture generation and independent reopening were outside the timer. Peak RSS covers the CLI process. Worksheet data used temporary disk space. Disk usage and total system memory were outside the measurement. All six reopened exports agreed on workbook and manifest semantics. [Raw trials and environment](benchmarks/step67-results.json).

To measure the current writer once on Linux, run the following from the checkout. The proof file records independently reopened output.

```bash
bench_dir=$(mktemp -d)
bench=benchmarks/throughput_100k.py
.venv/bin/python "$bench" generate "$bench_dir/data" 100000
.venv/bin/python "$bench" trial . "$bench_dir/data" "$bench_dir/export" "$bench_dir/metrics.json"
.venv/bin/python "$bench" verify "$bench_dir/data" "$bench_dir/export" "$bench_dir/proof.json"
printf 'Benchmark directory: %s\n' "$bench_dir"
```


One cold run on Lenovo Debian 13 processed the same 200,000 input rows in 44.086 s (4,536.6 input rows/s, 376.2 MiB peak CLI RSS). The input hashes, 104,000 outcomes and reopened workbook and manifest semantics matched all six Huawei trials.

## Release scope and license

The distribution version at the verified commit is `1.0.0`. The v1.0.0 scope for Flagship 1 includes the Python API, installed CLI, styled `reconciliation.xlsx` workbook and `manifest.json` audit package. The owner deferred a local GUI or UI wrapper. Interactive dashboard and UI work belongs to Flagship 3.

[MIT License](LICENSE)
