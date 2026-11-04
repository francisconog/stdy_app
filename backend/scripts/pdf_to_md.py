#!/usr/bin/env python3
"""Ad-hoc conversion of any PDF to Markdown with MarkItDown, figures saved as PNG and linked.

For exam booklets use the pipeline instead (`python -m ingest extract --exam poscomp --edition 2026`),
which also picks the right extractor per edition and can fix equations.

Usage (from backend/):
    python scripts/pdf_to_md.py file.pdf [more.pdf ...] [-o OUTPUT_DIR]
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ingest.core import markitdown  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdfs", type=Path, nargs="+", help="input PDF file(s)")
    ap.add_argument("-o", "--output-dir", type=Path, help="output directory (default: next to each PDF)")
    args = ap.parse_args()
    for pdf in args.pdfs:
        out_dir = args.output_dir or pdf.parent
        text, n = markitdown.convert(pdf, out_dir)
        (out_dir / f"{pdf.stem}.md").write_text(text, encoding="utf-8")
        print(f"Wrote {out_dir / f'{pdf.stem}.md'} ({n} figure{'s' if n != 1 else ''})")


if __name__ == "__main__":
    main()
