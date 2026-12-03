# Reconciliation engine state

Local state, 3 December 2026. The ten worked examples and the approved first USD implementation profile in `docs/reconciliation-contract.md` specify expected behavior.

## Completed

- Created the first local commit on `main`, `a8e3b33385cbb5789bd84f4b7a3b8cc868bf7dd4`, containing the seven bootstrap files.
- Added `.gitignore` and a credential-free `.env.example`. Added the project hook in `.githooks/pre-commit` and its regression test in `tests/test-pre-commit.sh`.
- Prepared `.github/workflows/secret-scan.yml` for pushes and pull requests. The workflow requests read access, fetches Git history, verifies the Gitleaks 8.30.1 archive, scans history, and runs the hook test.

- Wrote five synthetic contract examples covering unique keys and one-sided records, duplicate composite keys, empty amounts, incomplete keys, and invalid required headers.
- Added Examples 6 through 10 for ASCII spaces in keys, a UTF-8 decoding failure, an invalid non-key date, and a fixture-specific tolerance boundary.
- Recorded the approved USD profile and a six-pair worked check covering exact cents, excess precision, currency exceptions, tolerance and subtotal coverage.

## Verified

The following are operator-reported results from the primary openSUSE workstation on 2 December 2026.

- The protocol copy passed its SHA-256 check. Git reported 2.56.1. The installed scanner was identified from the RPM owning its executable as `gitleaks-8.30.1-1.4.x86_64`.
- Git ignored the tested private and generated paths and allowed the root environment template and reviewed synthetic fixture paths.
- With the local scanner, a staged synthetic credential blocked a first commit in a disposable repository even after the working copy was cleaned. A clean staged file committed successfully with the synthetic credential present only in the working copy. The project hook was enabled locally.
- During local rehearsal of the CI commands, the pinned scanner accepted clean history and detected a synthetic credential removed from a side branch, even though both branch tips were clean. The hook test also passed with that scanner.

- The seven candidate files passed the staged Gitleaks scan. The root commit passed the Step 7 check of its tree, executable bits, message, author, and committer. Both identity fields used `veyrit` and its GitHub noreply address.

As of 3 December 2026, the operator reported PASS on Huawei for the document checks in Steps 8 through 12. Example 3 records the selected policy of continuing with one linked exception when a unique pair has one empty amount. These checks verified the contract text.

The operator reported PASS on Huawei for Steps 14 through 18. Step 16 checked the invalid byte at offset 45. Step 18 checked all four pair outcomes and the exact USD totals in the contract.

The operator reported Step 19 PASS at local checkpoint `71e1e7933b83203d40d899f77c10ec9a67d82987` for the ten contract examples and STATE.md.

Automated engine verification covers Examples 1 and 2. Examples 3 through 10 and the full USD profile await end-to-end verification. A hosted GitHub Actions result and a fresh Lenovo/Debian clone run are pending. Workbook and manifest output and throughput also await verification.

## Known Edge Cases

- On the primary workstation, an empty Git diff opened an interactive pager. Set `GIT_PAGER=cat` for scripted Git commands.
- A failed file parse may leave the row count unknown. Missing or duplicate required headers need a file-level diagnostic.
- Two composite keys can collide if their fields are joined as plain text. A duplicated key on one side can make a unique record on the other side ambiguous.
- Example 3 distinguishes a zero-length amount from explicit zero. The first USD profile also distinguishes invalid text, excess precision, and missing, unsupported or differing currencies. Examples 8 and 9 cover a decoding failure and an invalid calendar date outside the key.
- Input permutations should preserve the logical result. A change to the order of source bytes changes what the manifest must hash.

## Step 14 key policy

The operator reported the five-example checkpoint at `e5a8793f7ab42cd2bb802664b31eee48bcc8ba57`. Example 6 records the approved default of preserving leading and trailing ASCII spaces in each key component for duplicate detection and pairing. Retain the original text for review.

## Step 15 key policy

Example 7 classifies a component made entirely of ASCII spaces as missing before duplicate detection and pairing. Each affected row is quarantined individually and its original text is retained. Rules for tabs and other Unicode whitespace in keys remain open.

## Step 16 encoding example

Example 8 specifies exact input bytes for a right-file UTF-8 decoding error after a valid record. It requires a file-level diagnostic and leaves the right total and ledger difference unavailable. Neither ledger receives final row dispositions.

## Step 17 date policy

Example 9 records the selected policy for an invalid declared date outside the unique key. Keep the rows linked, report the affected side, field and original value, and continue comparing valid amounts. All-row totals remain available when all amounts are known and no date filter applies.

## Step 18 tolerance example

Example 10 uses an inclusive two-cent absolute boundary for a single USD fixture. Exact equality, nonzero differences within tolerance, and differences outside tolerance are distinct outcomes. All signed differences contribute to the totals.

## Step 20 first USD implementation profile

The operator approved all four decisions. Accept signed ASCII decimal amounts in the contract grammar with zero to two fractional digits and reject excess precision without rounding. Use 0.00 USD tolerance by default and record any explicit whole-cent override. The boundary is inclusive. Compare only exact USD currencies. Report currency issues on the original rows and retain known subtotals with coverage when full totals are unavailable. The profile and worked check are specifications.

Step 21 began with a clean working tree on `main` at the Step 20 documentation checkpoint `dd9f38953d3879e507d45c501ccfee2fc9e79ffe`.

## Step 21 Example 1 reconciliation

`reconciliation.reconcile_csv(left_path, right_path)` reads two UTF-8 CSVs by header name and passes their rows to the keyed comparison. This slice requires unique, nonblank `txn_id` values per ledger, usable USD amounts and zero tolerance. It retains every original field and numbers data records from L1 and R1. Unsupported inputs raise an error before the caller receives a result.

On Python 3.13.18, `python3.13 -m unittest discover -s tests -p 'test_example1.py' -v` passed all three tests. Root discovery initially skipped the test directory. With the test package marker, `python3.13 -m unittest -v` also ran and passed all three.

- `test_contract` verified two pairs and two one-sided outcomes, including their signed contributions and all six source rows exactly once. Left and right totaled 18015 and 17337 cents. Both subtracting the totals and summing the contributions gave +678 cents.
- `test_reordering` verified the same outcomes by key and the same totals after changing the column orders and after independently moving each ledger's rows. The references followed the new record positions.
- `test_cent_change` changed TX-102's right amount to 38.08 in a temporary copy. Its pair difference became +62 cents, the right total became 17338 cents and the ledger difference became +677 cents. The other three outcomes matched the originals.

A byte comparison against the two Example 1 CSV blocks passed for both fixtures (75 bytes left, 74 right). Separate temporary-input checks confirmed rejection of duplicate IDs on either side, a blank ID, missing or unusable amounts, missing or unsupported currency, missing or duplicate headers, a short record and invalid UTF-8. A valid-input check covered signed amounts, explicit zero, variable decimal scale, surrounding spaces in an ID and a quoted multiline field.

## Step 22 read-only review

The Huawei operator reported a CLEAR static review of all eight Step 21 changes (STATE.md and seven new files), followed by a passing repository integrity check. The reviewer traced all six source rows and the +6.78 USD ledger difference. The three automated test cases recorded above ran during Step 21.

Two input policies remain open. The current reader rejects IDs made entirely of tabs or other Python whitespace. Only empty and all-ASCII-space keys have an approved missing-key rule. The reader also rejects duplicate optional column names so the field mapping retains every accepted value. Resolve these policies before claiming broader input support. Neither affects the Example 1 fixture.

## Step 23 Example 1 checkpoint

The Huawei operator reported that the reviewed Example 1 implementation passed the local Git checkpoint at `87a95595ca430b85746b2903a261f91361eb03cd`.

## Step 24 Example 2 reconciliation

`reconcile_csv(left_path, right_path, key_fields=("account", "ref"))` reads the two named fields into an ordered tuple and returns it in `Outcome.txn_id`. A repeated tuple gives each affected row its own outcome with its original fields and reference, a signed contribution and a `None` pair difference. The disposition identifies the side or sides with duplicates and both occurrence counts.

On Python 3.13.18, root discovery with `python3.13 -m unittest discover -v` passed all seven tests, three for Example 1 and four for Example 2.

- On the contract fixture, L2 and R1 paired on `("A", "B|C")` at 7.25 USD each. For `("A|B", "C")` (2 left, 1 right), L1, L3 and R2 contributed +12.00, +5.00 and -12.00 USD. The four outcomes covered all five rows once. The left total was 24.25 USD and the right total was 19.25 USD. The ledger difference and the sum of contributions both came to +5.00 USD.
- Changing column order on each side preserved every outcome. After independently moving the left and right rows, the pair was L3 and R2. The +12.00, +5.00 and -12.00 USD contributions followed their source records to L2, L1 and R1.
- Swapping the fixture ledgers produced a right duplicate (1 left, 2 right) and a -5.00 USD ledger difference. The both-sides case quarantined five rows for one key (2 left, 3 right). Its negative right amount contributed +0.25 USD. The transposed tuple `("C", "A|B")` received its own one-sided outcome. Totals were 24.25 and 25.05 USD, a difference of -0.80 USD.

`Example2Tests.test_duplicate_on_both_sides` also asserts that the original two-argument call raises `ValueError` for duplicate `txn_id` values on the left and on the right in separate calls.

Outside the unittest suite, a byte comparison matched the Example 2 CSVs to the contract blocks (74 bytes left, 59 right). A temporary check verified duplicate reasons and signed contributions for (2 left, 0 right) and (0 left, 2 right).

## Step 25 read-only review

On Huawei, agy reviewed the four tracked changes and three new files. It reported no engine defect in this scope and returned FINDINGS for the checkpoint chronology and test provenance. The review integrity gate passed. Step 26 corrects those two documentation findings.

## Exact Next Atomic Step

After the local Example 2 checkpoint passes, implement and test Example 3. For TX-301, retain L1 and R1 in one linked exception identifying the missing left amount. Its pair difference is unavailable. TX-302 and TX-303 pair equally. Verify all six rows once, the left known subtotal of 12.50 USD (2 of 3 rows), and the full right total of 12.50 USD (3 of 3). The full left total and ledger difference are unavailable. Preserve the Example 1 and 2 regression tests.

Use bounded local codex CLI prompts for vertical milestones, read-only agy CLI diff audits, and deterministic Konsole pass/fail gates. Deliver short Konsole scripts inline with GIT_PAGER=cat.
