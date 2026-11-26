"""POSCOMP booklets from 2016 on: MarkItDown reads them well, or page transcriptions (`--llm`, see
transcribe.py)."""
import sys
from pathlib import Path

import pymupdf

from ingest.core import markitdown
from ingest.core.equations import Clips, fix_equations
from ingest.core.figures import FOOTER_Y, HEADER_Y, replace_pdf_figures
from ingest.sources.base import ExtractOptions
from ingest.sources.poscomp import config, transcribe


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


def transcribed(pdf: Path) -> bool:
    """The booklet has all its page transcriptions."""
    return transcribe.transcripts(pdf).is_dir() and transcribe.is_transcribed(
        pdf, transcribe.question_pages(pymupdf.open(pdf), legacy=False))


def extract(pdf: Path, out_dir: Path, opts: ExtractOptions, transcribed: bool = False) -> Path | None:
    """caderno_<year>[_x].pdf -> caderno_<year>[_x].md + figures, in out_dir: from the text layer, or from the
    page transcriptions (made first with --llm)."""
    cost = 0.0
    if transcribed:
        pages = transcribe.question_pages(pymupdf.open(pdf), legacy=False)
        cost = transcribe.transcribe(pdf, pages, opts, legacy=False) if opts.llm else 0.0
        if gaps := transcribe.missing(pdf, pages):
            print(f"  {pdf.name}: pages {gaps} not transcribed; {pdf.stem}.md left as it was", file=sys.stderr)
            return None
        text, n = transcribe.assemble(pdf, pages, out_dir / f"{pdf.stem}_images", out_dir)
    else:
        text, n = markitdown.convert(pdf, out_dir, question=config.QUESTION_LINE)
        if opts.fix_equations:
            text = fix_equations(text, config.QUESTION_LINE, question_clips(pymupdf.open(pdf)), opts.model,
                                 opts.api_key)
    md_path = out_dir / f"{pdf.stem}.md"
    md_path.write_text(text, encoding="utf-8")
    print(f"  wrote {md_path.name} ({n} figure{'s' if n != 1 else ''}"
          + (", from the page transcriptions" if transcribed else "") + (f"; cost ${cost:.4f}" if cost else "") + ")",
          file=sys.stderr)
    return md_path


def replace_figures(pdf: Path, out_dir: Path) -> None:
    """Re-place the figures of an existing caderno_<year>[_x].md, keeping its text (`extract --figures-only`)."""
    md_path = out_dir / f"{pdf.stem}.md"
    if not md_path.is_file():
        print(f"  no {md_path.name}; run extract first", file=sys.stderr)
        return
    if transcribe.transcripts(pdf).is_dir():
        print(f"  {md_path.name} is transcribed: its figures come from the transcriptions' boxes", file=sys.stderr)
        return
    replace_pdf_figures(md_path, pdf, out_dir / f"{pdf.stem}_images", question=config.QUESTION_LINE)
