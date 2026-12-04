# Reconciliation engine contributor guide

## Scope and architecture

Build a local tool for reconciling two financial or operational datasets. The repository currently contains the safeguards and verification commands listed below. See `STATE.md` for the latest observed results.

Implement one reconciliation core in Python 3.13. Flagship 1 v1.0.0 covers the Python API, the installable CLI, the styled `reconciliation.xlsx` workbook and the `manifest.json` audit package. The owner deferred a local GUI or UI wrapper. Interactive dashboard and UI work belongs to Flagship 3. The installable CLI calls the Python reconciliation core. Keep input parsing, keyed comparison, and workbook and manifest generation separate so each can be tested against the same synthetic examples. Evaluate DuckDB or streaming ingestion against the 100,000-row workload before making a performance claim.

## Invariants to implement and test

- Select columns by declared header names. Match records using a single key or an ordered tuple of key fields. Keep key components distinct, including values that contain a separator. Permuting rows or columns must preserve the reconciliation outcomes.
- Account for every parsed source row exactly once on its input side. Quarantine missing keys, ambiguous duplicate-key groups, and unmatched records with explicit reasons. If a file cannot be parsed reliably, give a file-level error and identify the affected input.
- Parse money from its source text using exact decimal arithmetic. Specify the currency, scale, rounding point, and tolerance boundary in the comparison contract. Preserve the distinction between an empty amount and zero. Never silently convert currencies.
- Leave source files intact. Generate the workbook and JSON audit manifest from the same result set. Hash the exact input bytes and the finalized workbook with SHA-256. Reordered input can produce different file hashes while yielding the same matches and amounts.

## Working conventions

- Commit only generated or hand-authored synthetic examples. Use `tests/fixtures/synthetic/` for reviewed fixtures, `data/` for local inputs, and `output/` for local results. Keep credentials, private ledgers, and customer records out of Git.
- Specify expected outcomes for a small fixture before implementing its rule. Include malformed headers and dates, encoding failures, duplicate composite keys, and values exactly on and immediately either side of a tolerance boundary. Record unresolved policy choices in `STATE.md`.
- Keep the pre-commit hook and GitHub history scan active as the repository evolves. Do not suppress a genuine finding or weaken a test to make a check pass.

## Commands available today

Run from the repository root with Git and Gitleaks on PATH.

```bash
bash tests/test-pre-commit.sh
```

The test creates a disposable repository and checks both staged-file outcomes. To check whether *this checkout* also uses the project hook, run:

```bash
test .githooks/pre-commit -ef "$(git rev-parse --git-path hooks/pre-commit)"
```

After the first commit, scan fetched Git history with the same options as CI:

```bash
gitleaks git --redact=100 --no-banner --no-color --exit-code=42 --log-opts='--full-history --all --root --diff-merges=first-parent' .
```

Exit 42 means the history scan found a potential secret. Track hosted CI and clean-clone results separately. Before a v1.0.0 release, demonstrate that breaking a core invariant fails its tests, reproduce the documented setup and results in a fresh Debian clone, and verify published claims against the actual artifacts.
