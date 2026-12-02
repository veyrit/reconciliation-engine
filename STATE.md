# Reconciliation engine state

Local bootstrap checkpoint, 2 December 2026. This record covers repository safeguards. Product implementation begins with the reconciliation contract.

## Completed

- Initialized the local repository on `main`.
- Added `.gitignore` and a credential-free `.env.example`. Added the project hook in `.githooks/pre-commit` and its regression test in `tests/test-pre-commit.sh`.
- Prepared `.github/workflows/secret-scan.yml` for pushes and pull requests. The workflow requests read access, fetches Git history, verifies the Gitleaks 8.30.1 archive, scans history, and runs the hook test.

## Verified

The following are operator-reported results from the primary openSUSE workstation on 2 December 2026.

- The protocol copy passed its SHA-256 check. Git reported 2.56.1. The installed scanner was identified from the RPM owning its executable as `gitleaks-8.30.1-1.4.x86_64`.
- Git ignored the tested private and generated paths and allowed the root environment template and reviewed synthetic fixture paths.
- With the local scanner, a staged synthetic credential blocked a first commit in a disposable repository even after the working copy was cleaned. A clean staged file committed successfully with the synthetic credential present only in the working copy. The project hook was enabled locally.
- During local rehearsal of the CI commands, the pinned scanner accepted clean history and detected a synthetic credential removed from a side branch, even though both branch tips were clean. The hook test also passed with that scanner.

A hosted GitHub Actions result and a fresh Lenovo/Debian clone run are pending. Engine correctness, workbook and manifest output, and throughput have yet to be measured.

## Known Edge Cases

- A failed file parse may leave the row count unknown. Missing or duplicate required headers need a file-level diagnostic.
- Two composite keys can collide if their fields are joined as plain text. A duplicated key on one side can make a unique record on the other side ambiguous.
- Empty amounts, zero, mixed currencies, and values at a tolerance boundary need explicit expected outcomes. Exact normalization, rounding, and tolerance policies remain open.
- Input permutations should preserve the logical result. A change to the order of source bytes changes what the manifest must hash.

## Exact Next Atomic Step

At the pre-commit checkpoint, review the seven bootstrap paths and verify that both Git author and committer metadata are suitable for the public identity `veyrit`. Create the first local commit with the active hook and verify its tree.

Once that commit exists, the next engineering task is to specify the reconciliation contract using a small hand-checked synthetic pair with expected row dispositions and amounts. Record policy decisions before implementing the matcher.
