"""PDF -> markdown with MarkItDown (pdfminer), for PDFs it reads well: modern, single-column text layers.

MarkItDown drops embedded images and splits small raised/lowered text onto separate lines, so figures
are pulled from the PDF with PyMuPDF and super/subscripts are rebuilt from the PDF spans.
"""
import re
import sys
from collections import Counter
from pathlib import Path

import pymupdf

from ingest.core.figures import extract_data_uri_images, insert_pdf_figures
from ingest.core.text import RAISE_PT, SCRIPT_SIZE, fix_bullets, to_script


def fix_scripts(pdf: Path, markdown: str) -> tuple[str, int]:
    """Rewrite raised/lowered small text (x², ∫₀², log₂) that pdfminer split onto separate lines.

    For each PDF line with script spans, the Markdown region holding its normal-size pieces (with the
    displaced script text between or right after them) is replaced by the line rebuilt with Unicode
    super/subscripts.
    """
    doc = pymupdf.open(pdf)
    cursor, fixed, missed = 0, 0, 0
    for page in doc:
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                spans = [s for s in line["spans"] if s["text"]]
                main = max(spans, key=lambda s: len(s["text"].strip()), default=None)
                if main is None:
                    continue
                pieces: list[str] = [""]  # normal-size text runs, split wherever a script sits
                scripts: list[str] = []
                rebuilt = ""
                for s in spans:
                    if s["size"] <= SCRIPT_SIZE * main["size"] and s["text"].strip():
                        sup = s["origin"][1] < main["origin"][1] - RAISE_PT
                        scripts.append(s["text"].strip())
                        rebuilt += to_script(s["text"].strip(), sup)
                        pieces.append("")
                    else:
                        pieces[-1] += s["text"]
                        rebuilt += s["text"]
                if not scripts:
                    continue

                # the pieces in order; gaps between them hold only whitespace and displaced script text
                script_alt = "|".join(re.escape(t) for t in sorted(set(scripts), key=len, reverse=True))
                rebuilt = fix_bullets(rebuilt)
                pieces = [fix_bullets(p) for p in pieces]
                # whitespace-insensitive: pdfminer adds/drops spaces (e.g. around →)
                parts = [r"\s*".join(re.escape(c) for c in p if not c.isspace()) for p in pieces if p.strip()]
                if not parts:
                    continue
                gaps = [rf"(?P<g{i}>(?:\s*(?:{script_alt}))*\s*)" for i in range(len(parts) - 1)]
                pattern = parts[0] + "".join(g + p for g, p in zip(gaps, parts[1:]))
                m = re.compile(pattern).search(markdown, cursor)
                if m is None:
                    missed += 1
                    continue
                # script text not found in the gaps must follow right after (pdfminer moved it there)
                missing = Counter(scripts) - Counter(re.findall(script_alt, "".join(m.groupdict().values())))
                end = m.end()
                for tok in scripts:
                    while missing[tok] and (t := re.match(rf"\s*{re.escape(tok)}", markdown[end:])):
                        end += t.end()
                        missing[tok] -= 1
                if +missing:
                    missed += 1
                    continue
                markdown = markdown[:m.start()] + rebuilt.strip() + markdown[end:]
                cursor = m.start() + len(rebuilt.strip())
                fixed += 1
    if missed:
        print(f"warning: {missed} line(s) with super/subscripts not found in the Markdown; left as is", file=sys.stderr)
    return markdown, fixed


def convert(pdf: Path, out_dir: Path, question: re.Pattern | None = None) -> tuple[str, int]:
    """Return (markdown, number of figures); figures go to out_dir/<pdf stem>_images/. `question` matches a
    question's first line, so a figure never lands in the next question (see insert_pdf_figures)."""
    from markitdown import MarkItDown  # imported lazily: only this backend needs it

    out_dir.mkdir(parents=True, exist_ok=True)
    # keep_data_uris=True stops MarkItDown from truncating base64 payloads
    result = MarkItDown().convert(str(pdf), keep_data_uris=True)
    images_dir = out_dir / f"{pdf.stem}_images"
    text, n_inline = extract_data_uri_images(fix_bullets(result.markdown), images_dir, out_dir)
    text, n_pdf = insert_pdf_figures(pdf, text, images_dir, out_dir, question=question)
    text, _ = fix_scripts(pdf, text)
    return text, n_inline + n_pdf
