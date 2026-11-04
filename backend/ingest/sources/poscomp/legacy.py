"""POSCOMP booklets 2002-2015: layout extraction (MarkItDown glues words, splits LaTeX accents, and the
question/alternative markup changes from year to year).

Writes raw/<year>/caderno_<year>.md in the same format as the modern booklets ("QUESTÃO NN – ...",
"A) ..."), merging the booklets of multi-booklet years (2002, 2003: matemática, fundamentos, tecnologia).
"""
import re
import sys
from pathlib import Path

import pymupdf

from ingest.core import layout
from ingest.core.equations import fix_equations
from ingest.core.figures import fill_figure_markers, insert_pdf_figures
from ingest.core.text import unreadable
from ingest.sources.base import ExtractOptions
from ingest.sources.poscomp import config


def booklets(raw_dir: Path) -> list[Path]:
    pdfs = [p for p in sorted(raw_dir.glob("caderno*.pdf")) if "marcado" not in p.stem]
    return sorted(pdfs, key=lambda p: next((i for i, k in enumerate(config.BOOKLET_ORDER) if k in p.stem), 0))


def extract(year: str, raw_dir: Path, opts: ExtractOptions) -> Path | None:
    md_path = raw_dir / f"caderno_{year}.md"
    images_dir = raw_dir / f"caderno_{year}_images"
    pdfs = booklets(raw_dir)
    parts, clips, next_number, n_figures = [], {}, 1, 0
    for k, pdf in enumerate(pdfs):
        doc = pymupdf.open(pdf)
        prefix = f"{k + 1}_" if len(pdfs) > 1 else ""
        if unreadable("".join(page.get_text() for page in doc)):
            if not opts.llm:
                print(f"  {pdf.name}: unreadable text layer; rerun with --llm to transcribe it", file=sys.stderr)
                continue
            text = layout.transcribe_pages(doc, config.TRANSCRIBE_PROMPT, opts.model, opts.api_key, pdf.name)
            text = fill_figure_markers(text, doc, images_dir, prefix, config.FIGURE_MARKER)
            n_figures += len(re.findall(r"!\[", text))
            parts.append(text)
            numbers = [int(n) for n in config.QUESTION_LINE.findall(text)]
            next_number = max(numbers, default=next_number - 1) + 1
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
        text, n = insert_pdf_figures(pdf, markdown, images_dir, raw_dir, prefix=prefix)
        n_figures += n
        parts.append(text)
        clips.update(layout.question_clips(rows, headers, doc))

    if not parts:
        return None
    markdown = "\n\n".join(parts)
    if opts.fix_equations:
        markdown = fix_equations(markdown, config.QUESTION_LINE, clips, opts.model, opts.api_key)
    md_path.write_text(markdown, encoding="utf-8")
    found = sorted(int(n) for n in config.QUESTION_LINE.findall(markdown))
    missing = sorted(set(range(1, max(found, default=0) + 1)) - set(found))
    print(f"  wrote {md_path.name} ({len(found)} questions, {n_figures} figures"
          + (f"; missing {missing}" if missing else "") + ")", file=sys.stderr)
    return md_path
