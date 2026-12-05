# Example 1 walkthrough

Use the two committed synthetic ledgers. The run shows how three rows on each side produce four outcomes and a signed difference of +678 cents.

## Prepare the demo

Complete the [README setup](../README.md). In Konsole, from the repository root, create a fresh disposable directory for this take.

```bash
fixtures=tests/fixtures/synthetic
run_dir=$(mktemp -d)
.venv/bin/veyrit-reconcile "$fixtures/example1_left.csv" "$fixtures/example1_right.csv" "$run_dir/export"
```

Open `$run_dir/export/reconciliation.xlsx` in read-only mode. Arrange its Summary and Outcomes sheets, both input CSVs and a terminal so each is legible in the recording. To show another live run, repeat the block with a new directory.

For the final shot, compare the actual file hashes with the three labeled hashes in the manifest from the same run.

```bash
sha256sum "$fixtures/example1_left.csv" "$fixtures/example1_right.csv" "$run_dir/export/reconciliation.xlsx"
.venv/bin/python - "$run_dir/export/manifest.json" <<'PY'
import json
import sys
from pathlib import Path

manifest = json.loads(Path(sys.argv[1]).read_bytes())
for side in ("left", "right"):
    print(side, manifest["inputs"][side]["sha256"])
print(manifest["workbook"]["filename"], manifest["workbook"]["sha256"])
PY
```

## Recording cues

| Target time | Show | Say |
|---|---|---|
| 0–8 s | Two CSVs, three rows per side, with different header and row orders | “These synthetic USD ledgers share transaction IDs. Their rows and columns are in different orders.” |
| 8–17 s | The installed CLI command and the new export directory | “The command matches by transaction ID and writes a workbook and a JSON manifest.” |
| 17–30 s | The Summary sheet, with the three totals visible | “The left total is 180 dollars and 15 cents. The right total is 173 dollars and 37 cents. Left minus right is 6 dollars and 78 cents.” |
| 30–43 s | The four records on the Outcomes sheet | “TX-101 balances. TX-102 differs by 63 cents. TX-103 occurs only on the left and TX-104 only on the right. All six source rows are accounted for.” |
| 43–52 s | Both input digests and the closed workbook digest beside the manifest values | “These three SHA-256 values identify the exact input files and this run’s finished workbook.” |

Record one raw 45–60 second OBS MP4 under 100 MB. Check its actual duration, file size and legibility after recording. The cue times are a rehearsal target.
