"""POSCOMP booklets from 2016 on: MarkItDown reads them well."""
import sys
from pathlib import Path

import pymupdf

from ingest.core import markitdown
from ingest.core.equations import Clips, fix_equations
from ingest.core.figures import FOOTER_Y, HEADER_Y
from ingest.sources.base import ExtractOptions
from ingest.sources.poscomp import config


def question_clips(doc: pymupdf.Document) -> Clips:
    """Map each question number to the page regions it covers, from its heading to the next one."""
    starts = []
    for page in doc:
        # match per line: a heading often sits mid-block, after the previous question's options
        for block in page.get_text("dict")["blocks"]:
            texts = ["".join(span["text"] for span in line["spans"]) for line in block.get("lines", [])]
            for i, line in enumerate(block.get("lines", [])):
                text = texts[i] + (texts[i + 1] if i + 1 < len(texts) else "")  # number may wrap to next line
                m = config.QUESTION_PDF.match(text)
                if m:
                    starts.append((page.number, line["bbox"][1], int(m[1])))
    starts.sort()

    clips: Clips = {}
    for i, (pno, y0, num) in enumerate(starts):
        end_pno, end_y = starts[i + 1][:2] if i + 1 < len(starts) else (len(doc) - 1, FOOTER_Y)
        regions = []
        for p in range(pno, min(end_pno, pno + 2) + 1):  # at most 3 pages per question
            top = y0 - 4 if p == pno else HEADER_Y
            bottom = end_y - 2 if p == end_pno else FOOTER_Y
            if bottom - top > 20:
                regions.append((doc[p], pymupdf.Rect(doc[p].rect.x0, top, doc[p].rect.x1, bottom)))
        clips[num] = regions
    return clips


def extract(pdf: Path, out_dir: Path, opts: ExtractOptions) -> Path:
    """caderno_<year>[_x].pdf -> caderno_<year>[_x].md + figures, in out_dir."""
    text, n = markitdown.convert(pdf, out_dir)
    if opts.fix_equations:
        text = fix_equations(text, config.QUESTION_LINE, question_clips(pymupdf.open(pdf)), opts.model, opts.api_key)
    md_path = out_dir / f"{pdf.stem}.md"
    md_path.write_text(text, encoding="utf-8")
    print(f"  wrote {md_path.name} ({n} figure{'s' if n != 1 else ''})", file=sys.stderr)
    return md_path
