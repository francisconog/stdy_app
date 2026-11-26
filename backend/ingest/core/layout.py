"""Layout-based extraction for PDFs MarkItDown reads badly (older exams, glued words, LaTeX output).

Text is rebuilt row by row from span positions (PyMuPDF), question headers are found by trying several
header styles, and the result is rendered as markdown with uniform question headers and "A) ..."
alternatives. The exam-specific parts (header styles, section names, header format) come from the source.
"""
import re
from collections import Counter
from dataclasses import dataclass

import pymupdf

from ingest.core.text import RAISE_PT, SCRIPT_SIZE, SYMBOL_PIECES, fix_bullets, fix_text, fold, strip_fences, to_script

MARGIN = 0.07  # top/bottom share of the page where running headers, footers and page numbers live
ALTERNATIVE = re.compile(r"^\(?([a-eA-E])\)\s*(.*)$")
INLINE_MARK = re.compile(r"(?:^|\s)\(?([a-eA-E])\)(?=\s|$)")  # "A) -2 (b) -1 (c) 1" on one row
MATH = re.compile(r"\$\$.*?\$\$|\$[^$\n]*\$", re.DOTALL)  # LaTeX spans, where "(a, b, c)" is not a choice
PAGE_NUMBER = re.compile(r"(?:P[áa]gina\s+)?\d{1,3}\s*(?:de|/)\s*\d{1,3}", re.IGNORECASE)


@dataclass
class Row:
    text: str
    page: int
    y0: float
    y1: float
    x0: float
    size: float


def page_rows(page: pymupdf.Page) -> list[Row]:
    """Group the page's spans into visual rows (by vertical overlap), reading each row left to right."""
    spans = [s for b in page.get_text("dict")["blocks"] if b["type"] == 0
             for line in b["lines"] for s in line["spans"] if s["text"].strip()]
    groups: list[dict] = []
    for s in sorted(spans, key=lambda s: (s["bbox"][1], s["bbox"][0])):
        y0, y1 = s["bbox"][1], s["bbox"][3]
        h = max(y1 - y0, 0.1)
        for g in reversed(groups[-4:]):
            gh = g["y1"] - g["y0"]
            overlap = min(y1, g["y1"]) - max(y0, g["y0"])
            # tall glyphs (big brackets, integral signs) don't glue matrix rows together
            if overlap > 0.4 * min(h, gh) and max(h, gh) / min(h, gh) < 2.5:
                g["spans"].append(s)
                break
        else:
            groups.append({"y0": y0, "y1": y1, "spans": [s]})

    rows = []
    for g in groups:
        spans = sorted(g["spans"], key=lambda s: s["bbox"][0])
        main = max(spans, key=lambda s: len(s["text"].strip()))
        text, prev = "", None
        for s in spans:
            piece = s["text"]
            if prev is not None and s["bbox"][0] < prev["bbox"][2] - 1:
                # chunks drawn over each other (fake bold, or one-character overlaps): skip what
                # repeats the end of the text so far
                char_w = (prev["bbox"][2] - prev["bbox"][0]) / max(len(prev["text"]), 1)
                n = min(len(piece), round((prev["bbox"][2] - s["bbox"][0]) / max(char_w, 0.1)))
                while n and not text.endswith(piece[:n]):
                    n -= 1
                piece = piece[n:]
                if not piece.strip():
                    continue
            if s["size"] <= SCRIPT_SIZE * main["size"] and piece.strip():
                piece = to_script(piece.strip(), sup=s["origin"][1] < main["origin"][1] - RAISE_PT)
            elif prev is not None and s["bbox"][0] - prev["bbox"][2] > 0.15 * s["size"] and not text.endswith(" "):
                piece = " " + piece.lstrip()
            text += piece
            prev = s
        text = fix_bullets(SYMBOL_PIECES.sub(" ", fix_text(" ".join(text.split()))))
        text = " ".join(text.split())
        rows.append(Row(text, page.number, g["y0"], g["y1"], min(s["bbox"][0] for s in spans), main["size"]))
    return rows


def drop_furniture(rows: list[Row], doc: pymupdf.Document) -> list[Row]:
    """Remove rows in the top/bottom margins that repeat across pages or look like page numbers."""
    def in_margin(r: Row) -> bool:
        h = doc[r.page].rect.height
        return r.y1 < MARGIN * h or r.y0 > (1 - MARGIN) * h

    shape = lambda t: re.sub(r"\d+", "#", t)  # "Página 3" and "Página 4" repeat as one shape
    pages_with = Counter()
    for page in {r.page for r in rows}:
        pages_with.update({shape(r.text) for r in rows if r.page == page and in_margin(r)})
    repeated = {s for s, n in pages_with.items() if n >= max(2, 0.3 * len(doc))}
    return [r for r in rows if not PAGE_NUMBER.fullmatch(r.text)
            and not (in_margin(r) and (shape(r.text) in repeated or len(r.text) <= 12))]


def document_rows(doc: pymupdf.Document) -> list[Row]:
    return drop_furniture([r for page in doc for r in page_rows(page)], doc)


def split_inline_alternatives(text: str) -> list[str]:
    """Split a row holding several alternatives in letter order ("A) -2 (b) -1 (c) 1") into one per line.
    Markers inside $...$ are ignored: "$\\{(a,\\ 1-2a,\\ c) \\mid ...\\}$" holds no choice C."""
    math = [m.span() for m in MATH.finditer(text)]
    marks = [m for m in INLINE_MARK.finditer(text) if not any(a <= m.start() < b for a, b in math)]
    if len(marks) < 2 or marks[0].start() != 0:
        return [text]
    run = [marks[0]]
    for m in marks[1:]:
        if m[1].lower() == chr(ord(run[-1][1].lower()) + 1):
            run.append(m)
    if len(run) < 2:
        return [text]
    ends = [m.start() for m in run[1:]] + [len(text)]
    return [text[m.start():end].strip() for m, end in zip(run, ends)]


def find_headers(rows: list[Row], styles: dict[str, re.Pattern], start: int | None) -> tuple[str | None, dict[int, int]]:
    """Pick the header style giving the longest run of consecutive question numbers.

    A header only counts if alternatives follow it before the next number, which filters out numbered
    instructions, enumerations and matrix entries. Returns (style, {number: row index})."""
    alt_rows = [i for i, r in enumerate(rows) if ALTERNATIVE.match(r.text)]
    best: tuple[str | None, dict[int, int]] = (None, {})
    for style, rx in styles.items():
        cands = [(i, int(m[1])) for i, r in enumerate(rows) if (m := rx.match(r.text))]

        def has_alternatives(i: int, n: int) -> bool:
            nxt = next((j for j, k in cands if k == n + 1 and j > i), len(rows))
            return any(i < a < nxt for a in alt_rows)

        numbers = sorted({n for _, n in cands})
        firsts = [start] if start in numbers else numbers
        for n0 in firsts:  # a booklet may start mid-exam
            chain, pos, n = {}, -1, n0
            while True:
                options = [i for i, k in cands if k == n and i > pos]
                good = [i for i in options if has_alternatives(i, n)]
                if not good:
                    break
                chain[n], pos, n = good[0], good[0], n + 1
            if len(chain) > len(best[1]):
                best = (style, chain)
            if start in numbers:
                break
    return best


def render(rows: list[Row], headers: dict[int, int], header_rx: re.Pattern, header_format: str,
           sections: dict[str, re.Pattern], area_tag: re.Pattern | None = None) -> str:
    """Rows -> markdown with uniform question headers (`header_format`, e.g. "QUESTÃO {n:02d} – {rest}")
    and "A) ..." alternatives. `sections` maps a canonical heading to a regex on the folded row text."""
    header_at = {i: n for n, i in headers.items()}
    out: list[str] = []
    started = False
    prev: Row | None = None
    pending_letter = None
    left = {}  # page -> most common left edge
    for page in {r.page for r in rows}:
        edges = Counter(round(r.x0) for r in rows if r.page == page)
        left[page] = edges.most_common(1)[0][0]
    for i, r in enumerate(rows):
        section = next((name for name, srx in sections.items() if srx.match(fold(r.text))), None)
        if section:
            out += ["", section, ""]
            prev = None
            continue
        if i in header_at:
            started = True
            rest = header_rx.sub("", r.text, count=1)
            if area_tag:
                rest = area_tag.sub("", rest)
            out += ["", header_format.format(n=header_at[i], rest=rest.strip()).rstrip()]
            prev = r
            continue
        if not started:
            continue  # cover page and instructions
        text = r.text
        if (parts := split_inline_alternatives(text)) != [text]:
            out += ["", *(f"{m[1].upper()}) {m[2]}".rstrip() for m in map(ALTERNATIVE.match, parts))]
            prev = r
            continue
        if area_tag and area_tag.fullmatch(text.strip() + " "):
            continue  # area tag on its own line
        if pending_letter:
            out.append(f"{pending_letter}) {text}")
            pending_letter, prev = None, r
            continue
        if m := ALTERNATIVE.match(text):
            if not m[2]:
                pending_letter = m[1].upper()  # "(A)" alone; the text is on the next row
                continue
            text = f"{m[1].upper()}) {m[2]}"
        elif r.x0 - left[r.page] > 12:
            text = " " * (2 * round((r.x0 - left[r.page]) / 12)) + text  # indentation: pseudocode, centered math
        gap = prev is not None and (r.page != prev.page or r.y0 - prev.y1 > 0.8 * r.size)
        out += ["", text] if gap else [text]
        prev = r
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip() + "\n"


def question_clips(rows: list[Row], headers: dict[int, int], doc: pymupdf.Document) -> dict:
    """Page regions of each question, from its header row to the next header (for the equation pass)."""
    clips = {}
    starts = sorted((rows[i].page, rows[i].y0, n) for n, i in headers.items())
    for k, (page, y0, n) in enumerate(starts):
        end_page, end_y = starts[k + 1][:2] if k + 1 < len(starts) else (len(doc) - 1, None)
        regions = []
        for p in range(page, min(end_page, page + 2) + 1):
            rect = doc[p].rect
            top = y0 - 4 if p == page else rect.height * MARGIN
            bottom = end_y - 2 if (p == end_page and end_y is not None) else rect.height * (1 - MARGIN)
            if bottom - top > 20:
                regions.append((doc[p], pymupdf.Rect(0, top, rect.width, bottom)))
        clips[n] = regions
    return clips


def normalize_transcription(text: str) -> str:
    """One answer choice per line as "A) ...", whatever the model produced ("(A) 3 (B) 5" on one line too)."""
    out = []
    for line in strip_fences(text).split("\n"):
        if not ALTERNATIVE.match(line.strip()):
            out.append(line.rstrip())  # keeps indentation (pseudocode, display math)
            continue
        for part in split_inline_alternatives(line.strip()):
            m = ALTERNATIVE.match(part)
            out.append(f"{m[1].upper()}) {m[2]}".rstrip())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()
