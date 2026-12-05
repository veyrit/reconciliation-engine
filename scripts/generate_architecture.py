"""Generate the architecture diagram used in the README, using only the standard library."""

import argparse
from html import escape
from pathlib import Path


NODES = [
    ("inputs", 22, 22, "Left and right CSVs", "Original UTF-8 bytes", "Read-only inputs", "file"),
    ("api", 311, 22, "reconcile_csv", "Python API", "Runs reading and matching", "entry"),
    ("cli", 600, 22, "veyrit-reconcile", "Installed CLI", "Calls the API and full exporter¹", "entry"),
    ("read", 22, 163, "CSV reader", "Read named headers and fields", "Hash original bytes on each side", "stage"),
    ("compare", 311, 163, "compare_rows", "Group rows by declared keys", "Compare exact USD cents", "stage"),
    ("result", 600, 163, "Reconciliation result", "Outcomes, coverage and totals", "Input hashes and declarations", "stage"),
    ("manifest", 22, 304, "manifest.json", "SHA-256 for each input CSV", "and the finalized workbook", "artifact"),
    ("xlsx", 311, 304, "reconciliation.xlsx", "Styled, write-only workbook", "Closed before hashing", "artifact"),
    ("export", 600, 304, "write_export", "Consume the held result", "Publish a new output directory", "stage"),
]

# Arrow tips stop just before the destination; bends keep call and data paths distinct.
EDGES = [
    ("cli", "api", "M 600 65 H 557"),
    ("inputs", "read", "M 92 110 V 156"),
    ("api", "read", "M 431 110 V 134 H 184 V 156"),
    ("read", "compare", "M 262 207 H 304"),
    ("compare", "result", "M 551 207 H 593"),
    ("result", "export", "M 720 251 V 297"),
    ("export", "xlsx", "M 600 348 H 557"),
    ("xlsx", "manifest", "M 311 348 H 269"),
    ("export", "manifest", "M 720 392 V 428 H 142 V 398"),
]

COLORS = {
    "entry": ("#e9f0ff", "#758caf"),
    "file": ("#fff5df", "#b39b66"),
    "stage": ("#f2f5f7", "#98a5ad"),
    "artifact": ("#e6f3ef", "#6b9587"),
}


def render():
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 862 472" role="img" aria-labelledby="title desc">',
        '  <title id="title">CSV reconciliation and audit provenance</title>',
        '  <desc id="desc">The CLI calls the Python API. The reader hashes both input files. '
        'Matching produces the held result. The exporter writes a workbook, hashes its final '
        'bytes, and includes that digest and both input hashes in the manifest.</desc>',
        '  <defs><marker id="arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" '
        'markerHeight="8" orient="auto" markerUnits="userSpaceOnUse">'
        '<path d="M 0 0 L 8 4 L 0 8 Z" fill="#53616d"/></marker></defs>',
        '  <rect width="862" height="472" rx="12" fill="#ffffff"/>',
        '  <g fill="none" stroke="#53616d" stroke-width="2" stroke-linejoin="round" marker-end="url(#arrow)">',
    ]
    for source, target, path in EDGES:
        svg.append(f'    <path id="edge-{source}-{target}" d="{path}"/>')
    svg += ['  </g>', '  <g font-family="DejaVu Sans, Arial, sans-serif" text-anchor="middle">']
    for key, x, y, title, first, second, kind in NODES:
        fill, stroke = COLORS[kind]
        center = x + 120
        svg.extend([
            f'    <g id="node-{key}">',
            f'      <rect x="{x}" y="{y}" width="240" height="88" rx="10" fill="{fill}" stroke="{stroke}"/>',
            f'      <text x="{center}" y="{y + 29}" fill="#18283a" font-size="19" font-weight="bold">{escape(title)}</text>',
            f'      <text x="{center}" y="{y + 53}" fill="#334555" font-size="13.5">{escape(first)}</text>',
            f'      <text x="{center}" y="{y + 72}" fill="#334555" font-size="13.5">{escape(second)}</text>',
            '    </g>',
        ])
    svg.extend([
        '    <text x="431" y="422" fill="#334555" font-size="13.5">Manifest data from the same result</text>',
        '  </g>',
        '  <text x="22" y="459" fill="#42505d" font-family="DejaVu Sans, Arial, sans-serif" '
        'font-size="13">¹ The default CLI profile writes schema v4. The legacy profile selects compatible schemas 1–3.</text>',
        '</svg>',
    ])
    return ("\n".join(svg) + "\n").encode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    default = Path(__file__).resolve().parents[1] / "docs" / "architecture.svg"
    parser.add_argument("--output", type=Path, default=default, help="destination SVG (default: docs/architecture.svg)")
    args = parser.parse_args()
    args.output.write_bytes(render())


if __name__ == "__main__":
    main()
