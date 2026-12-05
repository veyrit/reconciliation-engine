# Reconciliation engine state

Release verification through 5 December 2026. The ten worked examples and the approved first USD implementation profile in `docs/reconciliation-contract.md` specify expected behavior.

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

Local engine verification covers Examples 1 through 10 and the first USD profile in the Step 39 test run. Steps 71–74 below record the subsequent hosted CI, Debian 13 clean-clone and walkthrough results for version 1.0.0. The Huawei gates verified workbook and JSON audit manifest export for Example 1 in Step 45, Example 2 in Step 48, Example 3 in Step 51 and the fully priced Example 4 in Step 54. Step 57 verified that Example 5’s two right-header failures produced no export and that its valid control produced a schema v1 workbook and manifest. Step 60 verified Examples 6 through 8, priced incomplete scalar keys and the OOXML escape guard. Step 61 recorded a CLEAR static review of Export Batch A. Step 64 recovery verified Export Batch B against Examples 9 and 10 and the first USD profile. The fresh read-only review of all ten corrected paths returned CLEAR. The Step 66 CLI checks are recorded below. The Step 67 local throughput, peak RSS and writer decision are recorded below.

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

## Step 27 Example 3 reconciliation

At the start of Step 27, `git rev-parse HEAD` returned the local Step 26 commit `2452d1054e89063979bb951a5963553b670e37ee` on `main`.

`reconcile_csv(left_path, right_path)` keeps a unique pair linked when exactly one amount is zero-length and its counterpart has a usable USD amount. The missing row has `amount_cents=None`. The outcome preserves both source references and all decoded fields, identifies the missing side in its disposition, and returns `None` for both `pair_difference_cents` and `contribution_cents`. Other keys continue normally.

`left_known_subtotal_cents` and `right_known_subtotal_cents` include every usable amount once in its own ledger. `left_coverage` and `right_coverage` give (usable rows, total rows). Full totals require complete coverage of the respective ledger. The ledger difference requires two full totals.

### Permanent tests

On Python 3.13.18, `python3.13 -m unittest discover -v` from the repository root passed all 11 tests. The seven Example 1 and 2 tests passed alongside four Example 3 methods. Each new method checks the three outcomes, both source references and parsed amounts per pair, all six actual rows and their raw fields exactly once, dispositions, signed differences and contributions, subtotals, coverage and full totals.

- On the contract fixture, TX-301 links L1 and R1 with the disposition `Linked exception, missing left amount`. R1's explicit zero counts as a usable right row. TX-302 and TX-303 each give a zero pair difference and contribution. The left known subtotal is 1250 cents (2 of 3), and the right subtotal and full total are 1250 cents (3 of 3). The full left total and ledger difference are `None`.
- Swapping the ledgers gives `Linked exception, missing right amount` for TX-301. Both subtotals are 1250 cents. The left total is complete (3 of 3), right coverage is 2 of 3, and the full right total and ledger difference are `None`.
- With independent row and column orders, TX-301 links L3 to R2. R2's -375 cents count toward the full right total of 876 cents (3 of 3). TX-303 contributes -1 cent. The left subtotal is 1250 cents (2 of 3), and the full left total and ledger difference are `None`.
- Replacing the empty field with `0.00` gives three equal pairs, each contributing zero. Both subtotals and both full totals are 1250 cents (3 of 3 on each side), and the ledger difference is zero.

### One-off checks

- Both Example 3 fixtures matched their contract CSV blocks byte for byte, including the final LF (68 bytes left and 72 right).
- On the Example 1 and 2 fixtures, the new known subtotals equaled their full totals. Coverage was 3 of 3 on both sides for Example 1, and 3 of 3 left and 2 of 2 right for Example 2.
- In a temporary run, one key had a missing left amount and another had a missing right amount. Including two usable one-sided rows gave known subtotals of -40 cents left and 560 cents right (3 of 4 on each side). Both full totals and the ledger difference were `None`. Both input files retained their original bytes.
- Sixteen temporary rejection cases raised `ValueError` with the expected diagnostics. They covered a single space on either side, other invalid nonempty text, excess precision, missing or unsupported currency, a blank key, a duplicate transaction ID, unsupported key fields, and missing or duplicate headers. Pairs with two empty amounts and empty amounts on unmatched or ambiguous composite-key rows also raised `ValueError`.

Examples 4 through 10, configurable tolerance and the remaining exception rules in the USD profile are outside Step 27.

## Step 28 read-only review

The Huawei operator reported a CLEAR static review of all seven Step 27 changes. The reviewer traced the six Example 3 rows, checked how missing amounts affect coverage and full totals, and reviewed compatibility with the Example 1 and 2 callers. The review integrity gate passed. The eleven-test execution is recorded under Step 27.

## Step 30 Example 4 reconciliation

Step 30 began on a clean `main` at the Step 29 HEAD `e1edffb85af22e46fa2ed0afbea68734473f21fc`.

With `key_fields=("account", "ref")`, the core checks for zero-length components before grouping. Each incomplete row with a usable USD amount receives its own quarantine outcome naming the missing fields. The outcome retains the ordered tuple and the original row on its input side. Its counterpart and pair difference are `None`. The row contributes its amount on the left or its negated amount on the right and counts once toward its own ledger's subtotal and coverage.

### Permanent tests

On Python 3.13.18, `python3.13 -m unittest discover -v` from the repository root passed all 15 tests. The four Example 4 methods check dispositions, pair differences, signed contributions, subtotals, coverage and full totals through the public API. They account for each source reference, parsed amount and original field mapping exactly once on its side.

- On the contract fixture, L1 and R2 each received `Quarantine, missing ref` and contributed +750 and -750 cents respectively. L2 and R1 paired on `("OPER", "R-11")` with a zero difference. Both ledgers totaled 1750 cents (2 of 2). The ledger difference and sum of contributions were zero.
- Repeated incomplete rows gave five individual quarantines, including four identical records and a right credit of -25 cents that contributed +25. The totals were 1500 cents left (2 of 2) and 1475 right (3 of 3). An incomplete right row with an empty amount raised `ValueError`.
- Empty accounts and tuples with both components empty gave four individual quarantines. The latter named both `account` and `ref`. The totals were -125 and 75 cents (2 of 2 on each side). Adding a complete pair with a missing left amount gave a linked exception at L3 and R3, left coverage of 2 of 3 and a full right total of 125 cents (3 of 3). The full left total and ledger difference were `None`. Removing the right `account` header raised a right-input error naming that header.
- Independent row and column permutations preserved two missing-ref quarantines, three duplicate-key quarantines (2 left, 1 right) and a unique pair contributing +3 cents. The references followed the moved rows. Totals were 2328 cents left (4 of 4) and 2200 right (3 of 3), a difference of +128 cents.

### One-off checks

- Both Example 4 CSV fixtures matched their respective contract blocks byte for byte, including the final LF (63 bytes each).
- Temporary calls checked both input sides for absent key headers, a duplicate header, a short row, invalid or excess-precision amounts, missing or unsupported currency, and the existing whitespace-only key guards. Empty amounts on incomplete, duplicate or unmatched rows, a pair with two empty amounts, blank default transaction IDs and an unsupported key declaration also raised the expected errors.
- A temporary run retained padded nonempty key components verbatim in the incomplete and paired outcomes. Both input files retained their original bytes. The full totals were 775 and 799 cents, a difference of -24 cents.

## Step 31 read-only review

On Huawei, agy returned CLEAR after reviewing all seven Step 30 changes. It traced the two individual missing-ref quarantines and the one complete pair, including their signed contributions and ledger totals. The review integrity check passed. The operator's fifteen-test run is recorded under Step 30.

## Step 33 Example 5 required headers

Step 33 began on a clean `main` at the Step 32 HEAD `8d63c33261a4ae8e6f765f4c19cb0eea5dc11088`.

The CSV reader includes every one-based column position of a repeated name in its file-level error. It counts decoded fields in source order. In both malformed contract runs, `reconcile_csv(left_path, right_path)` raises before matching or returning row dispositions or totals. The parsed right row count may remain unknown. The single TX-501 record in the valid left fixture gives the contract's hand check of 12.50 USD.

### Permanent tests

On Python 3.13.18, `python3.13 -m unittest discover -v` from the repository root passed all 19 tests. The four Example 5 methods call the public entry point. For every malformed input they assert a `ValueError` naming the side, path and field, and verify that the matcher received no calls.

- Case A identifies the missing right `amount` header. A separate valid control using the left fixture on both sides gives one equal TX-501 pair, two totals of 1250 cents and a zero ledger difference.
- Case B uses the same left fixture and identifies the duplicate right `amount` at columns 2, 3.
- Temporary left inputs identify a missing `currency` header and a repeated `currency` at columns 1, 4.
- A reordered right header reports all three `amount` columns, 1, 4, 6. The quoted `"amount"` decodes to the same name, and `"source,note"` occupies one column.

### One-off checks

- The three fixture files matched the Example 5 contract blocks byte for byte, including the final LF (40 bytes left, 27 right missing, 53 right duplicate).
- Against the Step 32 reader, the new tests failed on each of the three duplicate diagnostics because they omitted the column positions.
- On each ledger, a temporary file with one optional `memo,note` header retained its field value in an equal pair. Repeating that header raised a file-level `ValueError` on the affected side.

## Step 34 read-only review

On Huawei, agy returned CLEAR on all six Step 33 files. It traced both right-side header failures through the public entry point, including the missing `amount` and the duplicate `amount` in columns 2 and 3. Both stop before matching. The review integrity gate passed. The 19-test implementation run is recorded under Step 33.

## Step 36 Reconciliation Milestone 5 Batch Slice A

Step 36 began on a clean `main` at HEAD `dc7bbec78a71f19e12053266662cdd06d57bc91b`.

`reconcile_csv` compares the original decoded key fields. An empty or U+0020-only component sends a row with a usable USD amount to individual quarantine before grouping. Its disposition names every missing component. The outcome retains the scalar `txn_id` or the ordered `(account, ref)` tuple, including its original whitespace. This resolves the key whitespace question recorded in Steps 15 and 22.

### Permanent assertions

On Python 3.13.18, `python3.13 -m unittest discover -v` from the repository root passed all 32 tests. The 19 earlier tests ran alongside 13 public API tests in `tests/test_slice_a.py`, which creates its ledgers in a temporary directory.

- Example 6A gives two one-sided outcomes contributing +1000 and -1000 cents. In 6B the unpadded IDs pair and the trailing-space ID at L2 contributes the full +1000-cent ledger difference.
- Example 7A quarantines L1 and R1 separately for missing `ref` and preserves both spaces. In 7B the padded ref pairs L1 with R2 and the unpadded ref pairs L2 with R1. Both cases total 1000 cents per ledger.
- The key tests check each source reference, original field mapping and parsed amount once per side, as well as dispositions, pair differences, signed contributions, coverage, subtotals and full totals. They cover repeated incomplete keys on both ledgers, rows missing both `account` and `ref`, and distinct tab, nonbreaking space and em space IDs. Repeated complete padded IDs raise on either side. A repeated complete composite key identifies all three affected rows alongside distinct padded and unpadded accounts.
- Example 8 raises a file-level `ValueError` with the side, path and `invalid UTF-8 at byte offset 45`. Larger inputs contain 1,000 multibyte records before a malformed continuation or a truncated sequence at EOF. The expected start offset, 32767, comes from searching the original bytes. Each damaged input is tested on both sides with an assertion that the matcher receives no calls. The CSV controls check malformed quoting, quoted multiline fields, record numbering and original LF, CRLF and CR text.

### One-off checks

- Before implementation, root discovery passed all 19 existing tests. The initial Slice A tests against the starting engine exposed five key-validation errors and two UTF-8 diagnostic failures. For the larger input the old diagnostic reported decoder positions 0–1.
- Both Example 8 byte literals matched the contract byte for byte (56 bytes each). In a separate valid control, reconciling the left fixture with itself paired TX-801 and TX-802 with full coverage, 1500 cents per ledger and a zero difference. Calling the API with the malformed fixture on either side preserved both files' bytes.
- A comparison with the starting HEAD verified the five-file scope and the approved Batch Slice B subsection byte for byte. The Git index matched HEAD.

## Step 37 read-only review of Batch Slice A

On Huawei, agy returned CLEAR on all five Step 36 files and the review integrity gate passed. The reviewer traced the distinct padded keys, individual quarantines for missing components, and file-relative UTF-8 diagnostics before matching. Step 36 records the 32-test implementation run.

The reviewer noted a scaling limitation. The reader buffers bytes up to the next LF or end of file. A large CR-only input can put the entire file in that buffer before the reader splits it into lines. Peak memory and throughput remain unmeasured.

## Step 39 Flagship 1, Milestone 5 Batch Slice B

Step 39 began on a clean `main` at the Step 38 HEAD `fe584bf87e63d2ed91a5aa538fbf5443037801c0`.

`reconcile_csv` accepts the keyword-only settings `tolerance_cents=0` and `date_fields=()`. Each outcome carries its amount status, comparisons for declared dates and diagnostics identifying the side, record, header and original field text. Differing nonempty currencies on a linked pair receive a mismatch diagnostic on both rows. A unique pair with row issues stays linked. Usable USD money on either row still counts toward that side's coverage and subtotal. Pairs without issues retain the existing equal-amount and changed-amount dispositions.

### Permanent tests

On Python 3.13.18, `python3.13 -m unittest discover -v` from the repository root passed all 44 methods. The 32 existing methods ran with the revised Example 4 assertion. The 12 new methods in `tests/test_slice_b.py` generate synthetic CSVs in temporary directories and exercise the public entry point.

- In Example 9, L1's `2026-04-31` kept TX-901 linked to R1 with an unavailable date comparison and a zero amount difference. TX-902 compared equal on both fields. Both totals were 1500 cents and the net was zero. A separate two-date run accepted a leap day, identified an invalid right date at R2, and kept the signed differences of −3 and +2 cents. Tests also covered strict date spelling, required date headers and undeclared extra columns.
- In the six-key Step 20 check, A was equal and B contributed +1 cent at both settings. B was outside the default tolerance and within the inclusive 1-cent boundary. C through F were four linked exceptions. The known subtotals were 1350 cents left (3 of 6) and 1672 right (4 of 6). Both full totals and the net were unavailable.
- In Example 10, the signed differences at 2 cents were +1, −2, +3 and 0. The first two were within tolerance, the third was outside, and the fourth was equal. Totals of 10000 and 9998 cents gave a +2-cent net. Swapping ledgers preserved all four statuses and reversed every difference. Negative and fractional-cent settings raised `ValueError`.
- The grammar cases distinguished explicit zero, empty text, excess precision (including `1.230` and `1.235`) and invalid text. They also checked a 30-digit integer part with a one-cent fraction. Mixed cases retained independent amount, currency and date diagnostics and accounted for each original row once.
- One-sided, duplicate and incomplete-key quarantines retained their dispositions with bad money on either ledger. A usable −25-cent right credit contributed +25 cents. In the revised Example 4 case, all four rows received individual missing-ref quarantines. Unpriced R2 retained its empty amount, a missing-amount diagnostic and a `None` contribution. The full left total was 1500 cents (2 of 2). Right had 750 known cents (1 of 2), with its full total and the net unavailable.

### One-off probes

- Root discovery passed all 32 methods at the starting HEAD. Before the engine changes, the new expectations exposed the missing run settings and outcome fields, the reader's rejection of `1.230` and the old R2 missing-amount error.
- Independently reordering rows and columns in a temporary mixed pair and quarantine case preserved all five logical outcomes. Row references followed the moved records. Subtotals remained 1150 cents left (2 of 4) and 1325 right (4 of 4). Both files retained their original bytes in each run.
- On each side, a short record, malformed quoting and invalid UTF-8 at byte offset 54 after a row with field issues all raised file-level errors. A repeated declared date header identified columns 1 and 5. Across all eight runs, the matcher received no calls and both files retained their input bytes.

## Step 40 read-only review of Batch Slice B

On Huawei, agy returned CLEAR on all six Step 39 files. The review integrity gate passed. The reviewer traced the date exception in Example 9, the inclusive tolerance in Example 10, the six-key USD profile and the revised unpriced quarantine in Example 4. The 44-test run and separate Konsole checks belong to Step 39.

The reviewer recorded two nonblocking test coverage observations. The implementation reports currency mismatches on both linked rows. The permanent tests require a mismatch and check each reported diagnostic's provenance, without requiring both rows to receive it. The implementation also rejects boolean and whole-float tolerances. The permanent rejection cases cover a negative integer and fractional settings.

## Step 42

Step 42 began on a clean `main` at the Step 41 checkpoint `0fb586a197a196415f060bd40e6c73632ff41fdd`. The selected Flagship 1 milestone is Milestone 6, workbook and JSON audit export. Its first slice records exact input provenance.

`reconcile_csv` returns `left_input_sha256` and `right_input_sha256` as 64-character lowercase hex digests. The reader updates one SHA-256 per side with each original binary block before splitting lines or decoding UTF-8. That single pass covers the header through EOF. A comparison of decoded rows alone leaves both hashes at `None`.

On Python 3.13.18, `python3.13 -m unittest discover -v` from the repository root passed all 44 tests at the checkpoint. Before implementation, `python3.13 -m unittest -v tests.test_input_hashes` exposed the missing hash attribute on successful calls and passed the malformed-file case. After implementation, root discovery passed all 48 tests.

The four new tests use temporary synthetic files. Independent SHA-256 oracles checked LF, CRLF, bare CR, optional CSV quoting, an unterminated final line ending in multibyte UTF-8, and header-only inputs. Swapping the equivalent ledgers swapped the hashes and preserved the raw fields, L1 and R1 references, 1250-cent totals and source files. Replacing both pathnames immediately after opening left the original digests and the +25-cent pair difference intact. A truncated UTF-8 sequence at EOF raised the right-file error at its original byte offset before matching. In separate in-memory checks, the pathname-replacement test detected an extra hashing pass before parsing, an extra pass after parsing, and a rewind on the open stream.

The workbook, finalized-workbook SHA-256 and JSON audit manifest remain pending. The hosted GitHub Actions result, fresh Lenovo/Debian clone run and 100,000-row peak-memory and throughput measurements also remain pending.

## Step 43 read-only review of input hashes

The Huawei Step 43 gate passed. agy returned CLEAR on all five Step 42 files. It traced each digest from its opened binary stream through EOF and checked that a malformed input stops before a result is returned. Hashes remain unavailable for comparisons made from decoded rows alone. Full result equality now includes the input hashes, so equivalent CSV spellings can give identical outcomes and totals while their result objects compare unequal.

The 48 passing tests and three separate mutation checks were recorded during Step 42. Step 43 was a static review. The reviewer found no new whole-file buffer in the code. Peak memory and throughput remain unmeasured.

## Step 45

Step 45 began on a clean `main` at the Step 44 checkpoint `7d29606ce1a7e823df17292e901d4ea6392ab0b0`. After one call to `reconcile_csv`, the caller passes its result and a new child directory name to `reconciliation.export.write_export`. The parent directory must already exist. On the local POSIX filesystem, the exporter reserves the child name exclusively and prepares both files in a private sibling directory. It closes `reconciliation.xlsx`, hashes its finalized bytes and writes `manifest.json` last. A directory rename publishes the complete pair.

The export requires both Step 42 digests in 64-character lowercase hexadecimal, full USD coverage, and nonblank scalar transaction IDs. Each retained source row must have exactly `txn_id`, `amount` and `currency`. Header-only ledgers carry a digest and a zero row count. Results with diagnostics or declared date data require a wider schema. The workbook preserves the original field strings and each outcome's side-specific references. Missing counterparts and one-sided pair differences have blank cells.

Numeric cells accept integers from −999,999,999,999,999 through +999,999,999,999,999. The exporter checks the XLSX worksheet row limit including the header. Text cells accept up to 32,767 UTF-16 code units. XML-incompatible characters and embedded carriage returns raise `ValueError`. The prepared writer serializes a literal carriage return that would read back as a line feed.

### Setup and local verification

From the repository root, install the pinned export wheels in a Python 3.13 environment and run discovery.

```bash
python3.13 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: --require-hashes -r requirements-export.txt
.venv/bin/python -B -m unittest discover -v
```

A temporary environment installed openpyxl 3.1.5 and et_xmlfile 2.0.0 from the supplied local wheels with hash checking enabled. Its `pip check` passed. In the prepared Python 3.13.18 test environment, root discovery passed all 48 prior methods at the checkpoint. With the permanent export expectations in place, discovery reported the missing export module. After implementation, the supplied discovery command passed all 59 methods.

- Reopening the worked fixture export verified all four outcomes and six source rows. The totals were 18015 and 17337 cents, with a ledger difference of +678 cents. Independent SHA-256 calculations over both original inputs and the finished workbook matched the manifest. Both input files retained their bytes.
- The changed and reordered case retained its original hashes after both input paths were replaced. Its net was +23 cents at a 2-cent tolerance. The formula-looking ID `=clé+1`, the Excel error spelling `#N/A` and the original amount spellings all reopened as text.
- The tests exercised the integer boundaries, oversized text, incomplete amounts, composite keys, unrepresented fields and invalid digests. Occupied destinations, including empty directories and symlinks, kept their contents. Two writers produced one successful export. An injected failure during the manifest write left the existing files intact and the destination available for a successful retry.

## Step 46 read-only review of the Example 1 export

The Huawei Step 46 gate passed. agy returned CLEAR on all four Step 45 files. It traced the four outcomes, all six source rows, the +678-cent net and the origins of the three SHA-256 values. Step 45 produced and reopened the files and ran the 59 tests. Step 46 was a static review of the source and reported results.

The reviewer recorded three nonblocking observations. The amount comparison status can be derived from the signed pair difference and the recorded tolerance within the supported slice. Literal text shaped like an OOXML escape (such as `_x0041_`) warrants a reader interoperability check. The tested local POSIX publication and rollback cover cooperating writers and ordinary exceptions. Recovery after abrupt termination or power loss remains unverified.

## Step 48

Step 48 began on a clean `main` at the Step 47 checkpoint `4038e9a87e61adf393ada45b560212278dd0efe4`. `compare_rows` records the ordered `key_fields` on the result, including when both ledgers are header-only. The trailing field defaults to `("txn_id",)` for existing constructors. `reconcile_csv` supplies the two input digests from the byte streams used for parsing.

`write_export(result, output_dir)` selects the workbook columns and manifest version from that declaration. Scalar results use the Example 1 columns and `schema_version` 1. Composite results use `schema_version` 2 with top-level `key_fields` equal to `["account", "ref"]`. Both composite sheets put each raw key component in its own named text cell. On the Source rows sheet, `source_ref` holds the ledger position and `ref` holds the original CSV field. The exporter checks each included row's field names and ordered key values against its outcome. Both profiles share the Summary sheet, integer-cent representation, input digest checks, finalized-workbook hash and exclusive publication with rollback.

Root discovery passed the 59 existing methods at the checkpoint. Before implementation, the new permanent tests exposed the absent key declaration and the exporter's rejection of the worked tuple keys. With the prepared Python 3.13.18, `python -B -m unittest discover -v` from the repository root passed all 69 methods, including the ten in `tests/test_export_composite.py`.

- The reopened Example 2 workbook paired L2 and R1 on `("A", "B|C")` for zero cents. For `("A|B", "C")` the duplicate on the left gave L1, L3 and R2 separate quarantines with blank pair differences and contributions of +1200, +500 and −1200 cents. The four outcomes accounted for all five original rows once. The workbook and JSON both reported 2425 cents left, 1925 right and a +500-cent net. SHA-256 over each original input and the finalized workbook matched all three manifest digests.
- Swapping the ledgers moved the duplicate to the right, paired L1 with R2 and gave a −500-cent net. A separate run reopened `=1+1` and `#N/A` as literal key components and preserved padded text, a tab and the original amount spellings. After both input files were overwritten, that export still matched the original input hashes. Two header-only inputs produced the composite sheet headers, zero counts and zero totals.
- The tests rejected mixed key shapes, unsupported declarations, incomplete components, mismatched source keys and unrepresentable data. Comparisons made from rows alone required both input digests. Rejected exports released the destination and temporary files. A second write to a published Example 2 directory preserved both artifacts byte for byte.

Export of partially priced rows, incomplete keys, row diagnostics and date data remains pending. OOXML escape interoperability, recovery after abrupt termination, hosted CI, the fresh Debian clone and the 100,000-row memory and throughput measurements remain unverified.

## Step 49 read-only review of the Example 2 export

The Huawei Step 49 gate passed. Headless agy returned CLEAR on the four Step 48 files and reported no material defect. Step 48 ran the 69 tests and reopened the workbook and manifest. Step 49 reviewed the source and the reported results. It traced the two ordered keys, all five source rows, the +500-cent net and the three hash sources. The pre-implementation test failures are recorded in the Step 48 state entry.

A header-only ledger retains its input digest, selected key fields and zero row count. The result omits the original per-side header list and declared date fields. An unused extra header on an empty side, or a date declaration with both ledgers empty, can therefore pass export with no row values to omit. The composite path-replacement test overwrites both inputs in place. The legacy positional-constructor test checks the v1 manifest, and the existing scalar round-trip test covers the v1 workbook.

## Step 51

Step 51 began on a clean `main` at the Step 50 checkpoint `a67293155d1d198c0b8e034f39bec33c9909cc99`. `write_export(result, output_dir)` publishes schema version 3 when a scalar result contains a unique linked pair with one zero-length amount and a usable USD counterpart. It checks the missing diagnostic against the outcome and the actual source field. The Diagnostics sheet and manifest report the field once. The workbook keeps a blank cell for the empty field, and the manifest diagnostic retains the exact empty JSON string. Fully priced scalar and composite exports keep versions 1 and 2.

The prepared Python 3.13.18 interpreter passed the 69 original methods at the checkpoint. With the permanent expectations in place and the original exporter, discovery ran 82 methods and reported six errors at the complete-totals check. Additional rejection checks caught malformed and excess-precision raw text on rows claiming usable cents. The partial export checks that text against the existing USD amount parser. Reported subtotals, coverage, full totals and signed amounts come from the completed result. The supplied `python -B -m unittest discover -v` command passed all 82 methods, including the 13 in `tests/test_export_missing_amount.py`.

- Reopening the worked pair verified three outcomes and all six source rows once. TX-301 linked L1 to R1 with a missing left amount and literal right `0.00`. Its pair difference and contribution were blank. TX-302 and TX-303 each contributed zero. Both known subtotals were 1250 cents, with coverage of 2/3 left and 3/3 right. The full right total was 1250. The full left total and ledger difference were blank in the workbook and null in JSON.
- Swapping the inputs moved the diagnostic to R1 and the complete 1250-cent total to the left. Replacing the empty field with `0.00` produced three equal pairs in v1, full coverage on both sides, totals of 1250/1250 and a zero net. Separate v3 cases preserved a complete-side zero and reported multiple missing fields, including one on each side alongside priced one-sided rows.
- With reordered rows and columns, the missing left amount at L3 linked to a −375-cent counterpart at R2. Another pair contributed −1 cent at a tolerance of 1 cent. The full right total was 876 cents. After replacement of both input paths, the manifest hashes still matched the two original byte streams and the finalized workbook. Formula-like and Excel error keys and the original numeric spellings reopened as literal text.
- Rejection tests covered unsupported partial profiles, inconsistent diagnostics, dates, unrepresented fields, unpriced composite rows and XLSX limits. An interrupted manifest write released the destination and allowed a retry. A subsequent write to the occupied directory preserved both artifacts byte for byte. All export tests used temporary directories.

## Step 52 read-only review of the Example 3 export

The Huawei Step 52 gate passed. Headless agy returned CLEAR on all four Step 51 files. The reviewer traced TX-301's missing left amount, the explicit right zero, the linked diagnostic and the different meanings of a blank workbook cell, an empty JSON string, JSON null and numeric zero. Step 51 ran the 82 tests, reopened the workbook and manifest, and verified both input hashes and the finalized workbook hash. Step 52 was a static review.

The exporter takes subtotal and contribution arithmetic from the completed reconciliation result. For a partial export it also checks each source row's amount text, record references and coverage. The reviewer treated independent arithmetic checks for manually constructed results as optional future work. The permanent reordered case ran at one-cent tolerance. The separate harness probe used different CSV bytes and zero tolerance.

## Step 54

Step 54 began on a clean `main` at the Step 53 checkpoint `5e29cb645b5a48346c6d4cd94c9189feb144cb3c`. The prepared Python 3.13.18 interpreter passed all 82 existing tests. The 13 new methods in `tests/test_export_incomplete_key.py` specify the Example 4 workbook, manifest and rejection cases. The four existing rejection subcases for incomplete components now use empty amounts.

Before the exporter changed, discovery ran 95 methods. Seven new cases stopped at the requirement for nonblank composite components, including the worked example and the interrupted-publication test. The old exporter also published a complete key carrying a false missing-field reason. The first such publication occupied the next two subcases' destination. With a fresh temporary directory for each rejection, the baseline showed three failed assertions, one for each false reason, and the same seven errors.

`write_export(result, output_dir)` extends schema v2 to fully priced, individually quarantined composite rows. It checks the ordered source components and uses the core's missing-field rule to validate the disposition. Each incomplete outcome requires one source row, a blank pair difference, no amount status and the row's cents signed for its side. For a result containing an incomplete key, the exporter also checks each retained amount spelling against its cents, each side's source references for uniqueness and its coverage against the row count. Partially priced composites and incomplete scalar IDs still raise `ValueError`.

The prepared command `/tmp/flagship1-step54-1c6edj5l/export-env/bin/python -B -m unittest discover -v` passed all 95 methods. The export tests used temporary directories.

- Reopening the worked v2 workbook showed L1 and R2 in separate missing-ref quarantines on `("OPER", "")`. Their pair differences were blank and their contributions were +750 and −750 cents. L2 and R1 paired on `("OPER", "R-11")` with a zero difference and contribution. The three outcomes accounted for all four records once, with 2 of 2 priced on each side. The workbook and manifest both reported 1750 cents per side and a zero net. Independent SHA-256 calculations over both original inputs and the finalized XLSX matched the manifest. Both input files retained their bytes.
- Changing R2 to `7.25` gave separate +750 and −725 contributions, totals of 1750 and 1725 cents and a +25-cent net. Swapping the ledgers gave +725 and −750, with totals of 1725 and 1750 and a −25-cent net. Four identical incomplete records retained four distinct source positions alongside a complete duplicate-key group.
- Both composite sheets reopened zero-length components as blanks and all-space components as literal text of the original length. A tab and a nonbreaking space formed a complete pair. Formula-like and Excel error strings and the original amount spellings reopened as text. After both input paths were replaced, publication from the held result retained the original rows and hashes.
- Rejection tests covered false pairs, incorrect reasons and signs, false comparisons, inconsistent source data, repeated source references, incomplete coverage, invalid digests and spreadsheet limits. An interrupted manifest write released the destination and a retry published both files. A subsequent write to the occupied directory preserved both artifacts byte for byte. The existing Example 1 through 3 export tests passed with their v1, v2 and v3 schemas.

## Step 55 read-only review of the Example 4 export

The Huawei Step 55 gate passed. Headless agy reviewed all four Step 54 files, including the full new test file, and returned CLEAR. It traced the two individual missing-ref quarantines and the complete pair in the schema v2 workbook and manifest. Step 54 ran the 95 tests, reopened the export, checked both original input hashes and the finalized workbook hash, and verified the +25-cent and −25-cent controls. Step 55 reviewed the code and tests statically.

The reviewer treated additional validation of arithmetic and dispositions in manually constructed complete-key results as optional. Existing export tests establish schema and content compatibility. The retained sample files kept their bytes during the Step 55 review. Neither gate established that separate XLSX builds produce identical bytes.

## Step 57

Step 57 began on a clean `main` at the Step 56 checkpoint `b64d320289b001553c7a0cce5297121904edb001`. The three new tests in `tests/test_export_example5.py` exercise the Milestone 6 Example 5 export boundary with the public `reconcile_csv` and `write_export` calls. Each test uses byte-for-byte copies of the committed fixtures in a system temporary directory.

Both malformed right headers raised `ValueError` in `reconcile_csv`. Each diagnostic named the right input and its path. One reported `missing required header 'amount'` and the other reported `duplicate header 'amount' at columns 2, 3`. Each run stopped before returning a completed result, leaving the parsed right record count unknown. The destination stayed absent, and its parent contained only the two input files with their original bytes.

With the valid left fixture on both sides, one export produced the schema v1 workbook and manifest. The reopened workbook showed one equal TX-501 pair linking L1 and R1, with numeric zero for both the pair difference and contribution. The source sheet retained one row per side with amount text `12.50` and currency `USD`. Both summaries reported 1250 cents per side and a zero ledger difference. The manifest's left and right SHA-256 fields each matched the digest of the identical original input bytes. Its workbook digest matched a fresh SHA-256 of the finalized XLSX.

The prepared Python 3.13.18 interpreter passed all 95 tests at the starting checkpoint. The new module passed all three tests on its first run against the shipped engine and exporter. The prepared command `/tmp/flagship1-step57-ejqrvf8o/export-env/bin/python -B -m unittest discover -v` passed all 98 tests.

## Step 58 read-only review of the Example 5 export boundary

The Huawei Step 58 gate passed. Headless agy returned CLEAR on the two Step 57 files. It traced both malformed right headers to errors before reconciliation returned. The permanent tests checked the temporary directory and input bytes after each error. The failed right-side record count remained unknown.

Step 57 ran all 98 tests and independently reopened the valid TX-501 export. In separate trials, the new tests detected an altered workbook transaction ID even after its manifest hash was updated, and an incorrect value in each of the left input, right input and workbook digest fields. The two input hashes in this control are equal because both inputs use the same fixture. The control checks each field individually. Distinct-input and path-replacement coverage is recorded under Step 45.

Step 58 reviewed the code and reported observations statically. The reviewer left two test refinements optional. One would check the output parent in the permanent success case. The other would narrow the exception assertion to the reconciliation call. The separate Step 57 public-API check inspected the output parent after success.

## Step 60

Milestone 6 Export Batch A began on a clean `main` at the Step 59 HEAD `465f10c85a2da3ec2e18e818d8d7a84faa86ed6b`. The host reported the 98-test baseline.

Before changing the exporter, `.venv/bin/python -B -m unittest -v tests.test_export_batch_a tests.test_export_incomplete_key` ran 30 methods. Examples 6A, 6B, 7A, 7B and 8, the literal near misses and all 13 existing incomplete-key methods passed. The right-only, repeated-ID and linked missing-amount controls each errored with `export requires a nonblank scalar txn_id`. Rejection cases that retained a blank scalar outcome ID also stopped at that check. Eight assertions failed because the exporter accepted one false missing-ID reason and seven cases containing OOXML escapes.

Scalar and composite exports now share the core missing-field rule and the priced quarantine checks. Each empty or all-U+0020 ID needs an individual source reference, the exact missing-field reason, an unavailable pair difference and amount status, and its source cents signed for its side. Fully priced scalar results use v1. A separate compatibility case kept two priced empty-ID quarantines alongside a unique linked missing-amount pair in the existing v3 schema. The linked pair still requires a unique complete key.

The text writer rejects any substring matching `_x[0-9A-Fa-f]{4}_` with a `ValueError` identifying the sheet and literal token. This fail-closed policy covers `_x005F_`, mixed hex case and tokens embedded or repeated anywhere in a field. The tests reopened near misses literally, checked the original input bytes and the entire output parent after rejection, retried successfully at the same destination, and checked both published files after an occupied-name failure.

With the change, the same targeted command passed all 30 methods. The prepared Python 3.13.18 command `/home/operator/projects/veyrit/reconciliation-engine/.venv/bin/python -B -m unittest discover -v` passed all 115. A discovery ID check accounted for all 98 Step 59 methods and 17 distinct new ones.

- In v1, 6A kept plain L1 and trailing-space R1 separate with blank differences and contributions of +1000 and −1000 cents. Both totals were 1000 and the net was zero. In 6B the plain L1/R1 pair contributed zero. Padded L2 contributed +1000, giving totals of 2000 and 1000 and a +1000 net.
- In v2, 7A preserved the two spaces in each `ref` and quarantined L1 and R1 individually for missing `ref`, with blank differences and contributions of +1000 and −1000 cents. In 7B the padded ref linked L1/R2 at 4.00 USD and the plain ref linked L2/R1 at 6.00 USD. Both pairs contributed zero. Each case totaled 1000 cents per side with a zero net.
- The repeated scalar case reopened empty IDs as blank cells and three spaces as literal text on both sheets. Its four left and five right source rows included a negative amount and explicit zero. Totals were 625 and 350 cents with a +275 net. The worked exports checked every outcome and original source row, cell types, both summaries, labeled SHA-256 values over both original CSVs, and SHA-256 over the finalized XLSX. The temporary parent contained the original inputs and the published directory.
- Both 56-byte Example 8 inputs matched the contract, including the final LFs. `reconcile_csv` raised the right-input error naming the path and invalid UTF-8 at zero-based byte offset 45. The parsed right count remained unknown. The whole parent contained only the two CSVs with their original bytes.

The workbook checks used openpyxl in the supplied environment. The outer gate and mutation checks remain pending. Batch B still covers Examples 9 and 10, the full Step 20 USD profile, diagnostic or unpriced quarantines, and extra source columns. The CLI and Milestone 7 evaluation of streaming or DuckDB on 100,000 rows also remain pending.

## Step 60 outer gate and Step 61 read-only review

On Huawei, the Step 60 outer gate passed all 115 discovery methods (98 prior and 17 new) and all eight separate Batch A public-API checks. Repacked workbooks with unchanged cell contents passed the control. The gate detected all 14 injected defects across literal keys, quarantine signs, labeled input and workbook hashes, the UTF-8 failure boundary and OOXML escape handling.

Step 61 verified the four Step 60 file blobs and submitted their complete diff with supporting source to headless agy. The 92,513-byte review packet had SHA-256 `9c963f9da5ab4b5d3d902aa228cf55a349729a859a14253c64a411dda08680b2`. agy returned CLEAR on the exporter, both test modules and STATE.md. This was a static review. The test executions and mutation results belong to Step 60. Pinning the sheet name and literal token in the OOXML error assertions remains an optional refinement. All Batch A worksheet headers are fixed text.

## Step 63

Milestone 6 Export Batch B began on a clean `main` at the Step 62 local checkpoint `8f98308375518176d2932a14300c3d50dff8f30a`. The prepared Python 3.13.18 passed all 115 baseline methods. Before implementation, `.venv/bin/python -B -m unittest -v tests.test_export_batch_b` ran 22 new methods and reported 73 errors across methods and subcases. The Step 62 exporter rejected the `profile` keyword and the result constructor lacked the new provenance fields. The complete repeated scalar ID case passed on both input sides.

`write_export(result, output_dir, profile="full")` publishes schema v4 for empty, fully priced and partially covered results. The two-argument call retains schemas 1–3, including at explicit nonzero tolerances. The CSV reader captures each ordered header list in the same pass that parses and hashes the input bytes. File-backed results retain `left_headers`, `right_headers` and `date_fields`, including empty date declarations and header-only ledgers. A full export from decoded rows requires both original input digests and all three declarations. Older positional constructors and the row-list return from `read_ledger` remain supported.

V4 writes `reconciliation.xlsx` and `manifest.json` from the held result. Summary includes both known USD subtotals and usable row counts on every run. Outcomes keeps the ordered key components, disposition, side references, signed cents and amount status. Source rows places the left headers first, then the right-only names in right order. Its two metadata labels acquire `@` prefixes on collision. The manifest gives the labels and both original header lists, including a literal empty name. The lists distinguish an absent column from a present empty cell. Diagnostics emits each outcome diagnostic once. Date comparisons emits a boolean or blank for each outcome and declared field. Unavailable references, comparisons, statuses and cents use JSON null. Empty raw diagnostic text and empty key components retain their empty JSON strings.

The exporter checks source positions, group counts, usable cents and subtotals against the held rows. It uses the parser and core comparison rules to verify the diagnostics, status, dates and signed amounts on the existing links. All profiles share literal cell and header writing, worksheet emission, labeled input digests, the finalized workbook hash and exclusive publication with rollback.

The exact command `/home/operator/projects/veyrit/reconciliation-engine/.venv/bin/python -B -m unittest discover -v` passed all 137 methods. The discovery IDs accounted for all 115 Step 62 methods and 22 new ones. The Batch B tests used synthetic CSVs in default system temporary directories and reopened both artifacts.

- In Example 9, TX-901 retained L1’s invalid `posted_on` text `2026-04-31`, one diagnostic, a null date comparison and an equal zero-cent amount comparison. TX-902 compared true and equal. Totals were 1500/1500 cents with a zero net. Swapping inputs moved the diagnostic to R1. Separate multi-date cases reopened true, false and unavailable comparisons independently.
- Example 10 gave +1, −2, +3 and 0 cents at tolerance 2. The first two pairs were within tolerance, the third outside and the fourth equal. Totals of 10000 and 9998 gave +2 cents. Swapping inputs reversed every sign and preserved all four statuses.
- The six Step 20 keys ran together at the default and at 1 cent. A was equal. B kept +1 cent and changed from outside to within tolerance. C–F stayed linked exceptions. Left coverage was 1350 cents from 3/6 rows and right coverage was 1672 cents from 4/6. Both full totals and the ledger difference reopened as blanks and JSON null.
- Mixed scalar and composite inputs exercised all seven diagnostic reasons on each side, including one mismatch record per original row in a linked currency mismatch. The files retained separate reasons on the same row, priced date exceptions, credits, zero and unpriced quarantines. The checks accounted for every source row, including incomplete keys and ambiguous composite duplicates.
- Replaced input paths, including two header-only files, preserved the original declarations and hashes in the export. Optional headers, formula-like and Excel-error text, whitespace, leading zeros and the empty header round-tripped. In the collision case the metadata labels were `@@@side` and `@@source_ref`. The tests independently checked both labeled CSV hashes and SHA-256 over the closed XLSX.
- An unchanged workbook repack with a refreshed hash passed. The permanent assertions detected five independent worksheet edits with refreshed hashes and eight independent manifest edits, covering raw dates, optional fields, status, coverage, diagnostic provenance and all three digest fields. Forged results, unrepresentable text and unknown profiles raised errors. An interrupted manifest write released the output name for a successful retry from the held result. An occupied directory retained both files byte for byte.

Checks used openpyxl 3.1.5. A separate header-only run reopened exactly 16,384 columns including metadata, and the permanent suite rejected 16,385. Reduced worksheet limits exercised source, diagnostic and date row overflow and an exact-fit date sheet. Numeric cells retain the 15-digit integer bound. Three separate exports at tolerance 2 matched the Step 62 worksheet XML and ordered manifest fields for v1, v2 and v3, excluding the per-build workbook digest from that comparison.

The separate Step 63 outer gate, read-only review and local checkpoint are pending. Milestone 7 remains pending, including the CLI, the `write_only=True` and ingestion evaluation, and 100,000-row throughput and peak-memory measurements. External spreadsheet clients, abrupt-termination recovery, hosted CI and the fresh Debian clone remain unverified.

## Step 64

The Step 63 outer gate recorded 137 passing tests. The original agy review packet had SHA-256 `6dd3c2d9b02094dd532e1b01aed3fe69cde4e6567f355341eee754b4d6fb447c`. The review returned FINDINGS and held the checkpoint because invalid date declarations could reach the audit artifacts.

In the private copy, both CSV readers treated `""` as no dates and `"ab"` as the two existing headers `a` and `b`. With `("a", "a")`, the full manifest listed the date twice, the outcome map held one comparison and the workbook reported that comparison twice. A held result with two header-only ledgers also published with an active key, amount or currency declared as a date.

The owner's rule now checks the original declaration at both CSV entry points and independently on the held result before full export reserves a destination or creates a draft. Bare strings, malformed names, duplicates and overlap with an active key component, amount or currency raise a declaration-specific `ValueError`. Valid declarations keep their exact names and order, including inactive key names and a literal empty header. A missing declared column still gives a header error, and an invalid calendar value still gives a row diagnostic. Full export accepts an explicit empty declaration. A held `date_fields=None` still raises the missing-provenance error.

Private verification used the supplied Python 3.13.18 and system temporary directories. The four new permanent methods ran against the unchanged candidate first. The two rejection methods produced 102 failed subtest assertions, and the two control methods passed. After the repair, `/home/operator/projects/veyrit/reconciliation-engine/.venv/bin/python -B -m unittest discover -v` passed all 141 methods. The discovery IDs included all 137 prior methods and four new ones. The rejection cases checked the original CSV bytes and directory contents, with a fresh empty output parent for each held result.

Private before-and-after comparisons matched every field of the results passed to the legacy writer in all 16 subcases of the three migrated methods. The two linked key dates compared true and the one-sided composite date comparison was unavailable. Letting the writer accept each date-bearing fixture in a separate in-memory trial made its original rejection assertion fail.

The host's outer repair gates, fresh review and checkpoint are pending. The optional worksheet and record ordering changes, streaming, the CLI and the 100,000-row evaluation are deferred.

## Step 64 recovery and read-only re-review of Export Batch B

The Huawei recovery gate reused the repository’s `.venv` offline. It reproduced the duplicate declaration that emitted two workbook rows for one JSON comparison key. Before the repair, 71 of 90 invalid declarations were accepted. After the repair, all 90 were rejected across the two CSV entry points and full export of held results. Valid empty and multi-date declarations passed on both key shapes. Discovery passed all 137 methods before the repair and all 141 afterward.

The three migrated legacy tests passed equivalent held results to the exporter and each detected false acceptance. Recovery also verified the new rejection helper, Examples 9 and 10 in both orientations, all six Step 20 keys at 0 and 1 cent for both key shapes, diagnostic and header handling, provenance, publication integrity and XLSX column bounds. The permanent tests detected all seven separately injected artifact corruptions. The gate then applied the verified repair to the unstaged checkout.

Headless `agy` reviewed all ten corrected paths against Step 62 in a 130,413-byte packet with SHA-256 `7f22905e7e0a79e6332e682b0210ea170e1cafa7caac82f5d92d1c92e9ec6b0f`. The reviewer traced the declaration fix through both CSV entry points and the full exporter, closed the original finding and returned CLEAR with no blocking defects. The re-review was static. Broader mapping and set handling, additional permanent parameter cases and ordering refinements remain optional.

## Step 66 — Milestone 7, Slice 1

Starting checkpoint: `a19a27b21146e148812d27cd0b7c8497b878b69b`. Run from the repository root:

```bash
.venv/bin/python -m reconciliation.cli LEFT.csv RIGHT.csv NEW_OUTPUT_DIR
```

The default exports schema v4 with txn_id, zero tolerance and no declared dates. Use
`--key-field account --key-field ref` for the supported composite, `--tolerance-cents N`
for nonnegative whole cents, and repeated `--date-field NAME` for ordered dates.
`--profile legacy` requests compatible schemas 1–3. The destination parent must exist.
Exit 0 means successful export or help. Usage/configuration, input/CSV and export/destination
errors use 2, 3 and 4 respectively. Reconciliation differences can accompany a successful export.

In a private local checkout the existing repository .venv passed all 152 discovered methods,
including the 141 Step 65 methods. Separate subprocess checks reopened workbooks and manifests,
verified signed outcomes, input and workbook SHA-256 values, checked calendar diagnostics,
and checked exit codes and the entire fixture directory after failures.

## Step 67 — Milestone 7, Slice 2

Starting checkpoint: `44df6792639671c4d692f49afa26b2a0cc67f493`. The deterministic synthetic workload has 100,000 data rows
per side. Each trial runs the real schema v4 CLI in a fresh process. Three wall-clock
and peak RSS observations per writer appear in `benchmarks/step67-results.json`.
Baseline median: 65.203 s, 3,067.3 input rows/s, 1197.4 MiB peak RSS. Candidate median: 57.883 s, 3,455.3 input rows/s, 378.3 MiB peak RSS.
The measured write-only path was selected. The comparing rule, raw observations, input digests, per-trial artifact
digests, semantic checks and interpreter details are recorded with the results.

The baseline passed 152 discovery methods. The experiment passed 159
methods including all 152. Both were checked against reopened full/legacy artifacts, and
the experiment also passed the write-only formatting, bounds and failure-cleanup gates.
The timing excludes fixture generation and independent reopening. RSS is the peak of the
CLI process. Worksheet spools use temporary storage; total system memory and disk usage
were outside the timed comparison. The measurements describe this workload on this host.

Reproduce a run using the generate, trial and verify commands in `benchmarks/throughput_100k.py`.
Use the Step 66 commit for the baseline. The results name the SHA-256 of the exact
writer that was evaluated; a candidate below threshold remains in the private run directory.

## Step 68 — Installable package and Python 3.13 test CI

Starting checkpoint: `814f206c9e31857ca761fd8cf148f373fc74adc3`.

Flagship 1 v1.0.0 covers the Python API, the installable CLI, the styled `reconciliation.xlsx` workbook and the `manifest.json` audit package. The owner deferred a local GUI or UI wrapper. Interactive dashboard and UI work belongs to Flagship 3.

The owner selected MIT, with the notice `Copyright (c) 2026 veyrit`. The wheel
declares MIT, includes LICENSE, and installs the `veyrit-reconcile` command.
The distribution version `1.0.0rc1` identifies this pre-release package.

Huawei's local gates passed the 159 Step 67 tests and all 163 candidate
tests using the existing Python 3.13 environment. The wheel was built offline
and installed into a separate environment. With the working directory outside
the checkout, the installed API and CLI exercised Example 1. The reopened XLSX
and JSON reported a +678-cent difference. The two input digests and the digest
of the finished workbook matched independently computed SHA-256 values.

The new Python 3.13 workflow runs the suite and tests the installed package
alongside the existing history and hook scan workflow. Hosted results are pending.

## Step 69 — README, architecture and walkthrough preparation

Starting local checkpoint: `e5249b873ce1d850eb68a74300dfadf6c998315b`. The README documents the release
candidate's Python API, installed CLI, styled XLSX workbook and JSON audit
manifest. The owner deferred a local GUI wrapper to future work, with
interactive dashboard and UI work planned for Flagship 3.

The local gates exercised the documented setup and synthetic Example 1
against the installed package, checked the published benchmark figures
against the committed Step 67 observations, and checked reproduction of the
architecture SVG. The workbook and manifest reported a +678-cent difference.
All 163 existing test methods passed on Huawei. The walkthrough script and
synthetic example are prepared for OBS. Actual footage, length and file size
await capture and inspection.

## Step 70 — Local release verification and version 1.0.0

Starting local checkpoint: `7d2d378502308d8b9de98e09f1ea1d5e801602a9`. All 163 existing test methods passed
for the 1.0.0 candidate on Huawei. The offline build produced the MIT-licensed
`veyrit-reconciliation-engine` 1.0.0 wheel. A separate environment installed
that wheel and ran the API, console command and module CLI on the synthetic
Example 1 ledgers. The reopened workbook and manifest reported +678 cents.
SHA-256 checks covered both inputs and the finalized workbook.

The mutation check ran four distinct faults in disposable copies. Each named
test passed on its clean control, failed by assertion on the changed behavior,
and passed again on the clean implementation. To repeat the check from the
repository root and retain its JSON receipt, run:

```bash
proof_dir=$(mktemp -d)
.venv/bin/python -I -B scripts/verify_mutations.py --receipt "$proof_dir/mutations.json"
```

| Deliberate fault | Existing test that detected it |
|---|---|
| signed-ledger-difference | `tests.test_example1.Example1Tests.test_contract` |
| unknown-total | `tests.test_example3.Example3Tests.test_contract` |
| inclusive-tolerance | `tests.test_slice_b.SliceBTests.test_example10_at_two_cents_and_swapped` |
| labeled-input-hash | `tests.test_input_hashes.InputHashTests.test_header_only_files_and_decoded_rows` |

## Steps 71–74 — Release evidence and claims audit

The verified implementation is commit `ac632062ef5378dd0dae3bf6e663c08dcdc10822`. The release covers the Python API, installed CLI, styled workbook and JSON audit manifest. The owner deferred a local GUI wrapper and assigned interactive dashboard work to Flagship 3.

- **Public branch and CI.** The outgoing `main` contained 24 reachable commits and passed the local Gitleaks history scan before publication. Both push workflows passed on the verified commit. [Python 3.13 tests](https://github.com/veyrit/reconciliation-engine/actions/runs/47510885596/attempts/1) · [Secret scan](https://github.com/veyrit/reconciliation-engine/actions/runs/47510885600/attempts/1)
- **Fresh Debian 13 clone.** Lenovo ran the documented setup, passed all 163 tests, recorded four mutation kills with passing clean and restored controls, and regenerated the architecture SVG byte for byte. The installed API and CLI reproduced Example 1. The version 1.0.0 wheel matched Huawei’s SHA-256, `c990bdacfba5d190e41272d2c6f76484a2701be40acf8b17901f1dd0568532f4`.
- **Workload reproduction.** On 100,000 synthetic rows per side, Lenovo verified 104,000 outcomes, the two input hashes and the same workbook and manifest semantics as all six Huawei trials. The single Lenovo observation was 44.086 s, 4,536.6 input rows/s and 376.2 MiB peak CLI RSS. The Step 67 table reports Huawei medians from three runs per writer.
- **Walkthrough.** The local OBS MP4 measured 51.967 s and 2,198,428 bytes at 1920 × 1200. Its SHA-256 was `7fe68f9403b3604de413de12ccb20cee6208903e7f26f8b423fc3cfa151f675b`. The operator reported silent audio and confirmed on playback that all five shots and the three file/manifest digest pairs were legible. Example 1 accounted for six source rows in four outcomes, with USD totals of $180.15 and $173.37 and a signed difference of +$6.78.
- **Claims audit.** The documentation checkpoint reconciles the README with the verified implementation, MIT license, architecture diagram, recorded benchmark observations and walkthrough evidence. The measurements and hosted run links identify the implementation commit above.

## Exact Next Atomic Step

Publish the documentation checkpoint on `main` and verify both hosted workflows on that exact commit. The `v1.0.0` tag and GitHub Release are pending the owner’s publication decision.
