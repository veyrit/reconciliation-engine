# Reconciliation engine state

Local contract checkpoint, 3 December 2026. The five worked examples in `docs/reconciliation-contract.md` specify expected behavior.

## Completed

- Created the first local commit on `main`, `a8e3b33385cbb5789bd84f4b7a3b8cc868bf7dd4`, containing the seven bootstrap files.
- Added `.gitignore` and a credential-free `.env.example`. Added the project hook in `.githooks/pre-commit` and its regression test in `tests/test-pre-commit.sh`.
- Prepared `.github/workflows/secret-scan.yml` for pushes and pull requests. The workflow requests read access, fetches Git history, verifies the Gitleaks 8.30.1 archive, scans history, and runs the hook test.

- Wrote five synthetic contract examples covering unique keys and one-sided records, duplicate composite keys, empty amounts, incomplete keys, and invalid required headers.

## Verified

The following are operator-reported results from the primary openSUSE workstation on 2 December 2026.

- The protocol copy passed its SHA-256 check. Git reported 2.56.1. The installed scanner was identified from the RPM owning its executable as `gitleaks-8.30.1-1.4.x86_64`.
- Git ignored the tested private and generated paths and allowed the root environment template and reviewed synthetic fixture paths.
- With the local scanner, a staged synthetic credential blocked a first commit in a disposable repository even after the working copy was cleaned. A clean staged file committed successfully with the synthetic credential present only in the working copy. The project hook was enabled locally.
- During local rehearsal of the CI commands, the pinned scanner accepted clean history and detected a synthetic credential removed from a side branch, even though both branch tips were clean. The hook test also passed with that scanner.

- The seven candidate files passed the staged Gitleaks scan. The root commit passed the Step 7 check of its tree, executable bits, message, author, and committer. Both identity fields used `veyrit` and its GitHub noreply address.

As of 3 December 2026, the operator reported PASS on Huawei for the document checks in Steps 8 through 12. Example 3 records the selected policy of continuing with one linked exception when a unique pair has one empty amount. These checks verified the contract text. Engine behavior remains untested.

A hosted GitHub Actions result and a fresh Lenovo/Debian clone run are pending. Engine correctness, workbook and manifest output, and throughput have yet to be measured.

## Known Edge Cases

- On the primary workstation, an empty Git diff opened an interactive pager. Set `GIT_PAGER=cat` for scripted Git commands.
- A failed file parse may leave the row count unknown. Missing or duplicate required headers need a file-level diagnostic.
- Two composite keys can collide if their fields are joined as plain text. A duplicated key on one side can make a unique record on the other side ambiguous.
- Example 3 distinguishes a zero-length amount from explicit zero. General normalization, rounding, tolerance and its boundary, and currency handling remain open. Malformed dates and encoding failures still need worked examples.
- Input permutations should preserve the logical result. A change to the order of source bytes changes what the manifest must hash.

## Exact Next Atomic Step

Decide whether key fields preserve surrounding whitespace by default. Use the JSON strings `"INV-7"` and `"INV-7 "` to distinguish the inputs. Record the effect on pairing and on duplicate detection before implementation.
