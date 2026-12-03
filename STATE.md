# Reconciliation engine state

Local contract checkpoint, 3 December 2026. Ten worked examples in `docs/reconciliation-contract.md` specify expected behavior.

## Completed

- Created the first local commit on `main`, `a8e3b33385cbb5789bd84f4b7a3b8cc868bf7dd4`, containing the seven bootstrap files.
- Added `.gitignore` and a credential-free `.env.example`. Added the project hook in `.githooks/pre-commit` and its regression test in `tests/test-pre-commit.sh`.
- Prepared `.github/workflows/secret-scan.yml` for pushes and pull requests. The workflow requests read access, fetches Git history, verifies the Gitleaks 8.30.1 archive, scans history, and runs the hook test.

- Wrote five synthetic contract examples covering unique keys and one-sided records, duplicate composite keys, empty amounts, incomplete keys, and invalid required headers.
- Added Examples 6 through 10 for ASCII spaces in keys, a UTF-8 decoding failure, an invalid non-key date, and a fixture-specific tolerance boundary.

## Verified

The following are operator-reported results from the primary openSUSE workstation on 2 December 2026.

- The protocol copy passed its SHA-256 check. Git reported 2.56.1. The installed scanner was identified from the RPM owning its executable as `gitleaks-8.30.1-1.4.x86_64`.
- Git ignored the tested private and generated paths and allowed the root environment template and reviewed synthetic fixture paths.
- With the local scanner, a staged synthetic credential blocked a first commit in a disposable repository even after the working copy was cleaned. A clean staged file committed successfully with the synthetic credential present only in the working copy. The project hook was enabled locally.
- During local rehearsal of the CI commands, the pinned scanner accepted clean history and detected a synthetic credential removed from a side branch, even though both branch tips were clean. The hook test also passed with that scanner.

- The seven candidate files passed the staged Gitleaks scan. The root commit passed the Step 7 check of its tree, executable bits, message, author, and committer. Both identity fields used `veyrit` and its GitHub noreply address.

As of 3 December 2026, the operator reported PASS on Huawei for the document checks in Steps 8 through 12. Example 3 records the selected policy of continuing with one linked exception when a unique pair has one empty amount. These checks verified the contract text. Engine behavior remains untested.

The operator reported PASS on Huawei for Steps 14 through 18. Step 16 checked the invalid byte at offset 45. Step 18 checked all four pair outcomes and the exact USD totals. Engine verification is pending.

A hosted GitHub Actions result and a fresh Lenovo/Debian clone run are pending. Engine correctness, workbook and manifest output, and throughput have yet to be measured.

## Known Edge Cases

- On the primary workstation, an empty Git diff opened an interactive pager. Set `GIT_PAGER=cat` for scripted Git commands.
- A failed file parse may leave the row count unknown. Missing or duplicate required headers need a file-level diagnostic.
- Two composite keys can collide if their fields are joined as plain text. A duplicated key on one side can make a unique record on the other side ambiguous.
- Example 3 distinguishes a zero-length amount from explicit zero. General normalization, rounding, tolerance and its boundary, and currency handling remain open. Examples 8 and 9 now cover a decoding failure and an invalid calendar date outside the key.
- Input permutations should preserve the logical result. A change to the order of source bytes changes what the manifest must hash.

## Step 14 key policy

The operator reported the five-example checkpoint at `e5a8793f7ab42cd2bb802664b31eee48bcc8ba57`. Example 6 records the approved default of preserving leading and trailing ASCII spaces in each key component for duplicate detection and pairing. Retain the original text for review.

## Step 15 key policy

Example 7 classifies a component made entirely of ASCII spaces as missing before duplicate detection and pairing. Each affected row is quarantined individually and its original text is retained. Tabs and other Unicode whitespace, general rounding, tolerance, and currency policies remain open.

## Step 16 encoding example

Example 8 specifies exact input bytes for a right-file UTF-8 decoding error after a valid record. It requires a file-level diagnostic and leaves the right total and ledger difference unavailable. Neither ledger receives final row dispositions.

## Step 17 date policy

Example 9 records the selected policy for an invalid declared date outside the unique key. Keep the rows linked, report the affected side, field and original value, and continue comparing valid amounts. All-row totals remain available when all amounts are known and no date filter applies.

## Step 18 tolerance example

Example 10 uses an inclusive two-cent absolute boundary for a single USD fixture. Exact equality, nonzero differences within tolerance, and differences outside tolerance are distinct outcomes. All signed differences contribute to the totals. General tolerance, rounding, and currency policies remain open.

## Exact Next Atomic Step

Agree the first implementation profile before writing engine code. Use the ten examples to review accepted amount text and scale, excess precision and rounding, the default tolerance and its boundary, and how to report unsupported or mismatched currencies. Example 10's two-cent boundary applies only to its fixture. Broader policies remain open pending approval.

After the contract and profile are locked, use bounded local codex CLI prompts for vertical milestones, read-only agy CLI diff audits, and deterministic Konsole pass/fail gates. Deliver short Konsole scripts inline with GIT_PAGER=cat.
