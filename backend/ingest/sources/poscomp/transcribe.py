"""Booklets transcribed page by page with a vision model (`extract --llm`), as for GRE.

The text layer flattens tables, matrices and fractions, scrambles scripts and loses symbols drawn with custom
fonts; a transcription of the page image has none of these problems. Each page's transcription is kept in
raw/<edition>/transcripts/<booklet>/page_NN.md, so a re-run only pays for pages not transcribed yet, and a page
corrected by hand is picked up by `extract` without --llm (free). Figures are cropped from the boxes the model
reports, snapped to the embedded image a box overlaps.

A model can invent a page (a plausible question that isn't there, under another number), so each reply is
checked against the page's text layer, whose words and question numbers are right even where its layout is not:
the same question numbers, and most words in common both ways. A reply that fails is retried once with the text
layer as a reference; failing again, it is kept as page_NN.rejected.md and the booklet is not assembled.

Models box a grid of pictured choices badly (boxes missing or under the wrong letter), but the PDF has them
exactly: embedded images with their choice labels ("a)") beside them in the text layer. Assembly puts each one in
its choice when the transcription leaves those choices empty, and warns about embedded images no box points to.
"""
import re
import sys
from pathlib import Path

import pymupdf

from ingest.core import layout, llm
from ingest.core.figures import FIGURE_BOX, box_marker, box_rect, crop_figure_boxes, pixmap, raster_rects, snap_target
from ingest.core.text import fix_text, fold, strip_fences, unreadable
from ingest.sources.base import ExtractOptions
from ingest.sources.poscomp import config

# "**Questão 7.**", "QUESTÃO 07 -": the header format parse expects ("QUESTÃO 07 – ")
HEADER = re.compile(r"^\s*\**\s*QUEST[ÃA]O\s+0?(\d{1,2})\s*\**\s*[–.:-]?\s*\**\s*", re.MULTILINE | re.IGNORECASE)
NOT_WORDS = re.compile(r"\$\$.*?\$\$|\$[^$\n]*\$|\[FIGURE:[^\]]*\]|```.*?```", re.DOTALL)  # math, figures, code
MIN_PRECISION = 0.8  # share of the reply's words that are on the page (invented pages: under 0.4)
MIN_RECALL = 0.7  # share of the page's words in the reply (dropped questions; good pages: 0.85 and up)
MIN_WORDS = 20  # a text layer with fewer words (scans) can't be checked against
CHOICE_LABEL = re.compile(r"^\(?([a-eA-E])\)$")  # a choice letter printed beside a pictured choice: "a)", "(B)"
LABEL_DISTANCE = 30  # pt: how far from its picture a choice label may be


def transcripts(pdf: Path) -> Path:
    return pdf.parent / "transcripts" / pdf.stem


def page_file(pdf: Path, page: int, suffix: str = ".md") -> Path:
    return transcripts(pdf) / f"page_{page + 1:02d}{suffix}"


def page_numbers(doc: pymupdf.Document, legacy: bool) -> dict[int, list[int]] | None:
    """The questions whose header is on each page, from the text layer; None when it is unreadable."""
    if unreadable("".join(page.get_text() for page in doc)):
        return None
    if legacy:
        rows = layout.document_rows(doc)
        _, headers = layout.find_headers(rows, config.HEADER_STYLES, None)
        if not headers:
            return None
        return {p: sorted(n for n, i in headers.items() if rows[i].page == p) for p in range(len(doc))}
    return {page.number: sorted({int(m[1]) for line in page.get_text().splitlines()
                                 if (m := config.QUESTION_PDF.match(line))}) for page in doc}


def question_pages(doc: pymupdf.Document, legacy: bool) -> list[int]:
    """0-based pages to transcribe: from the first page with a question header in the text layer to the last
    page (pages without questions come back as config.NO_QUESTIONS); every page of an unreadable booklet."""
    numbers = page_numbers(doc, legacy)
    first = min((p for p, ns in numbers.items() if ns), default=0) if numbers else 0
    return list(range(first, len(doc)))


def is_transcribed(pdf: Path, pages: list[int]) -> bool:
    return all(page_file(pdf, p).is_file() for p in pages)


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W\d_]{4,}", fold(fix_text(NOT_WORDS.sub(" ", text))))


def check(reply: str, layer: str, numbers: list[int] | None) -> list[str]:
    """What is wrong with a page's transcription, compared with its text layer (nothing: [])."""
    text = strip_fences(reply).strip()
    got = [] if text == config.NO_QUESTIONS else sorted({int(m[1]) for m in HEADER.finditer(text)})
    problems = [f"questions {got or 'none'} instead of {numbers or 'none'}"] if numbers is not None and got != numbers else []
    ref, words = _words(layer), _words(text)
    if len(ref) >= MIN_WORDS and text != config.NO_QUESTIONS:
        on_page, kept = set(ref), set(words)
        precision = sum(w in on_page for w in words) / max(len(words), 1)
        recall = sum(w in kept for w in ref) / len(ref)
        if precision < MIN_PRECISION:
            problems.append(f"only {precision:.0%} of its words are on the page")
        if recall < MIN_RECALL:
            problems.append(f"it has only {recall:.0%} of the page's words")
    return problems


def _hint(numbers: list[int] | None) -> str:
    if numbers is None:
        return ""
    if not numbers:
        return "\n\nNo question starts on this page: it continues the previous page, or has no questions."
    return f"\n\nThe questions starting on this page are: {', '.join(map(str, numbers))}."


def transcribe(pdf: Path, pages: list[int], opts: ExtractOptions, legacy: bool) -> float:
    """Transcribe the pages not transcribed yet, or whose stored transcription fails the check (all of them
    with --force); returns the cost. A page that fails twice is not saved (see the module docstring)."""
    doc = pymupdf.open(pdf)
    numbers = page_numbers(doc, legacy)
    cost = 0.0
    for p in pages:
        out, layer = page_file(pdf, p), doc[p].get_text()
        expected = numbers.get(p, []) if numbers is not None else None
        if out.is_file() and not opts.force:
            if not (problems := check(out.read_text(encoding="utf-8"), layer, expected)):
                continue
            out.replace(page_file(pdf, p, ".rejected.md"))
            print(f"  {pdf.name} p{p + 1}: stored transcription rejected ({'; '.join(problems)}); transcribing again",
                  file=sys.stderr)
        prompt = config.TRANSCRIBE_PROMPT + _hint(expected)
        image = pixmap(doc[p]).tobytes("png")
        for attempt in (1, 2):
            try:
                reply = llm.vision(opts.model, opts.api_key, prompt, [image])
            except llm.LLMError as e:  # no usable reply (e.g. the output budget ran out): try once more
                cost += e.cost
                reply, problems = None, [f"no reply: {e}"]
                continue
            cost += reply.cost
            if not (problems := check(reply.text, layer, expected)):
                break
            prompt = (config.TRANSCRIBE_PROMPT + _hint(expected)
                      + config.TRANSCRIBE_RETRY.format(problems="; ".join(problems), text=fix_text(layer).strip()))
        out.parent.mkdir(parents=True, exist_ok=True)
        if problems:
            if reply is not None:
                page_file(pdf, p, ".rejected.md").write_text(reply.text, encoding="utf-8")
            kept = f"kept the earlier {out.name}" if out.is_file() else "not saved"
            print(f"  warning: {pdf.name} p{p + 1}: transcription failed twice ({'; '.join(problems)}); {kept}. "
                  f"Run --llm again (maybe with another --llm-model) or write {out.name} by hand", file=sys.stderr)
            continue
        out.write_text(reply.text, encoding="utf-8")
        print(f"  {pdf.name} p{p + 1}: transcribed" + (" (second try)" if attempt == 2 else "")
              + (f" (${reply.cost:.4f})" if reply.cost else ""), file=sys.stderr)
    return cost


def choice_images(page: pymupdf.Page) -> dict[str, pymupdf.Rect]:
    """Embedded images that are answer choices, by letter: each has a choice label within LABEL_DISTANCE (the
    closest wins). Empty unless at least two, one per letter."""
    labels = [(m[1].upper(), pymupdf.Rect(w[:4])) for w in page.get_text("words") if (m := CHOICE_LABEL.match(w[4]))]
    found: dict[str, pymupdf.Rect] = {}
    for image in raster_rects(page):
        def distance(r: pymupdf.Rect) -> float:
            c = (r.tl + r.br) / 2
            return max(image.x0 - c.x, 0, c.x - image.x1) ** 2 + max(image.y0 - c.y, 0, c.y - image.y1) ** 2
        near = min(((distance(r), letter) for letter, r in labels), default=None)
        if near and near[0] <= LABEL_DISTANCE ** 2:
            if near[1] in found:
                return {}  # two pictures for one letter: not a row of choices
            found[near[1]] = image
    return found if len(found) >= 2 else {}


def place_choice_images(text: str, page: pymupdf.Page) -> str:
    """Put the page's pictured choices (choice_images) in the question whose choices of those letters are empty,
    each as an exact figure box; the model's boxes for those pictures are dropped, wherever it put them."""
    images = choice_images(page)
    if not images:
        return text
    pictures = list(images.values())

    def boxes_a_picture(line: str) -> bool:
        return any(snap_target(box_rect(m, page), pictures) for m in FIGURE_BOX.finditer(line))

    lines = layout.normalize_transcription(text).split("\n")
    starts = [0] + [i for i, line in enumerate(lines) if HEADER.match(line)] + [len(lines)]
    for a, b in zip(starts, starts[1:]):
        block = lines[a:b]
        at = {m[1].upper(): i for i, line in enumerate(block) if (m := layout.ALTERNATIVE.match(line.strip()))}
        if not set(images) <= set(at):
            continue
        bounds = sorted(at.values()) + [len(block)]
        body = {letter: block[i:bounds[bounds.index(i) + 1]] for letter, i in at.items()}  # a choice's lines

        def content(letter: str) -> str:
            first, *more = body[letter]
            return FIGURE_BOX.sub("", " ".join([layout.ALTERNATIVE.match(first.strip())[2], *more])).strip()

        if any(content(letter) for letter in images):
            continue  # those choices have text: the pictures belong elsewhere
        out = [line for line in block[:bounds[0]] if not boxes_a_picture(line)]
        for letter in sorted(at):
            out += ([f"{letter}) {box_marker(images[letter], page)}"] if letter in images
                    else [line for line in body[letter] if not boxes_a_picture(line)])
        lines[a:b] = out
        return "\n".join(lines)
    return text


def unboxed_images(text: str, page: pymupdf.Page) -> list[pymupdf.Rect]:
    """The page's embedded images no figure box of the transcription stands for."""
    claimed = [snap_target(box_rect(m, page), raster_rects(page)) for m in FIGURE_BOX.finditer(text)]
    return [image for image in raster_rects(page) if image not in claimed]


def missing(pdf: Path, pages: list[int]) -> str:
    return ", ".join(str(p + 1) for p in pages if not page_file(pdf, p).is_file())


def assemble(pdf: Path, pages: list[int], images_dir: Path, md_dir: Path, prefix: str = "",
             legacy: bool = False) -> tuple[str, int]:
    """Markdown from the stored transcriptions (free): uniform headers and alternatives, figures cropped. Pages
    that fail the check (corrected by hand, perhaps) are used anyway, with a warning."""
    doc = pymupdf.open(pdf)
    numbers = page_numbers(doc, legacy)
    parts, n_figures = [], 0
    for p in pages:
        text = strip_fences(page_file(pdf, p).read_text(encoding="utf-8")).strip()
        expected = numbers.get(p, []) if numbers is not None else None
        if problems := check(text, doc[p].get_text(), expected):
            print(f"  warning: {pdf.name} p{p + 1}: {'; '.join(problems)} (check {page_file(pdf, p).name})",
                  file=sys.stderr)
        if text == config.NO_QUESTIONS:
            continue
        text = place_choice_images(text, doc[p])
        if unboxed := unboxed_images(text, doc[p]):
            print(f"  warning: {pdf.name} p{p + 1}: {len(unboxed)} embedded image(s) without a figure box; to add "
                  f"them, write {', '.join(box_marker(r, doc[p]) for r in unboxed)} where they belong in "
                  f"{page_file(pdf, p).name}", file=sys.stderr)
        text, n = crop_figure_boxes(text, doc[p], images_dir, md_dir, prefix, snap=raster_rects(doc[p]))
        n_figures += n
        text = HEADER.sub(lambda m: f"QUESTÃO {int(m[1]):02d} – ", text)
        parts.append(layout.normalize_transcription(text))
    return "\n\n".join(parts) + "\n", n_figures
