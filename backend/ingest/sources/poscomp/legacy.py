"""POSCOMP booklets 2002-2015: layout extraction (MarkItDown glues words, splits LaTeX accents, and the
question/alternative markup changes from year to year), or page transcriptions (`--llm`, see transcribe.py).

Writes raw/<year>/caderno_<year>.md in the same format as the modern booklets ("QUESTÃO NN – ...",
"A) ..."), merging the booklets of multi-booklet years (2002, 2003: matemática, fundamentos, tecnologia).
"""
import sys
from pathlib import Path

import pymupdf

from ingest.core import layout
from ingest.core.equations import fix_equations
from ingest.core.figures import insert_pdf_figures, replace_pdf_figures
from ingest.core.text import unreadable
from ingest.sources.base import ExtractOptions
from ingest.sources.poscomp import config, transcribe


def booklets(raw_dir: Path) -> list[Path]:
    pdfs = [p for p in sorted(raw_dir.glob("caderno*.pdf")) if "marcado" not in p.stem]
    return sorted(pdfs, key=lambda p: next((i for i, k in enumerate(config.BOOKLET_ORDER) if k in p.stem), 0))


def transcribed(raw_dir: Path) -> bool:
    """Every booklet of the year has all its page transcriptions."""
    return all(transcribe.is_transcribed(pdf, transcribe.question_pages(pymupdf.open(pdf), legacy=True))
               for pdf in booklets(raw_dir)) if (raw_dir / "transcripts").is_dir() else False


def extract(year: str, raw_dir: Path, opts: ExtractOptions) -> Path | None:
    md_path = raw_dir / f"caderno_{year}.md"
    images_dir = raw_dir / f"caderno_{year}_images"
    pdfs = booklets(raw_dir)
    parts, clips, next_number, n_figures, cost = [], {}, 1, 0, 0.0
    for k, pdf in enumerate(pdfs):
        doc = pymupdf.open(pdf)
        prefix = f"{k + 1}_" if len(pdfs) > 1 else ""
        pages = transcribe.question_pages(doc, legacy=True)
        if opts.llm or transcribe.is_transcribed(pdf, pages):
            cost += transcribe.transcribe(pdf, pages, opts, legacy=True) if opts.llm else 0.0
            if gaps := transcribe.missing(pdf, pages):
                print(f"  {pdf.name}: pages {gaps} not transcribed; {md_path.name} left as it was", file=sys.stderr)
                return None
            text, n = transcribe.assemble(pdf, pages, images_dir, raw_dir, prefix, legacy=True)
            n_figures += n
            parts.append(text)
            numbers = [int(n) for n in config.QUESTION_LINE.findall(text)]
            next_number = max(numbers, default=next_number - 1) + 1
            print(f"  {pdf.name}: assembled from {len(pages)} transcribed page(s)", file=sys.stderr)
            continue
        if unreadable("".join(page.get_text() for page in doc)):
            print(f"  {pdf.name}: unreadable text layer; rerun with --llm to transcribe it", file=sys.stderr)
            continue

        rows = layout.document_rows(doc)
        style, headers = layout.find_headers(rows, config.HEADER_STYLES, next_number)
        if not headers:
            print(f"  {pdf.name}: no questions found", file=sys.stderr)
            continue
        numbers = sorted(headers)
        print(f"  {pdf.name}: questions {numbers[0]}-{numbers[-1]} ({len(numbers)}), style {style!r}", file=sys.stderr)
        next_number = numbers[-1] + 1
        markdown = layout.render(rows, headers, config.HEADER_STYLES[style], config.HEADER_FORMAT,
                                 config.LEGACY_SECTIONS, config.AREA_TAG)
        text, n = insert_pdf_figures(pdf, markdown, images_dir, raw_dir, prefix=prefix,
                                     question=config.QUESTION_LINE)
        n_figures += n
        parts.append(text)
        clips.update(layout.question_clips(rows, headers, doc))

    if not parts:
        return None
    markdown = "\n\n".join(parts)
    if opts.fix_equations:  # only questions with clips: transcribed booklets have LaTeX already
        markdown = fix_equations(markdown, config.QUESTION_LINE, clips, opts.model, opts.api_key)
    md_path.write_text(markdown, encoding="utf-8")
    found = sorted(int(n) for n in config.QUESTION_LINE.findall(markdown))
    missing = sorted(set(range(1, max(found, default=0) + 1)) - set(found))
    print(f"  wrote {md_path.name} ({len(found)} questions, {n_figures} figures"
          + (f"; missing {missing}" if missing else "") + (f"; cost ${cost:.4f}" if cost else "") + ")",
          file=sys.stderr)
    return md_path


def replace_figures(year: str, raw_dir: Path) -> None:
    """Re-place the figures of an existing caderno_<year>.md, keeping its text (`extract --figures-only`)."""
    md_path = raw_dir / f"caderno_{year}.md"
    pdfs = booklets(raw_dir)
    if not md_path.is_file():
        print(f"  no {md_path.name}; run extract first", file=sys.stderr)
    elif (raw_dir / "transcripts").is_dir():
        print(f"  {md_path.name} is transcribed: its figures come from the transcriptions' boxes", file=sys.stderr)
    elif len(pdfs) != 1:
        print(f"  {md_path.name} merges {len(pdfs)} booklets; re-extract it (--force) to re-place its figures",
              file=sys.stderr)
    else:
        replace_pdf_figures(md_path, pdfs[0], raw_dir / f"caderno_{year}_images", question=config.QUESTION_LINE)
