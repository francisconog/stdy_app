"""Figures: save embedded PDF images (and base64 images in markdown) as PNG files linked from the text."""
import base64
import binascii
import bisect
import hashlib
import io
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import quote

import pymupdf

from ingest.core.text import fix_text

try:
    from PIL import Image
except ImportError:  # Pillow only needed for non-PNG sources
    Image = None

MIN_SIZE = 40  # ignore images smaller than this (pt): logos, bullets
HEADER_Y, FOOTER_Y = 50, 800  # blocks ending above / starting below these (pt) are page header/footer
MIN_SKELETON = 8  # letters/digits an anchor needs before it is searched loosely (see _find_anchor)
FIGURE_LINK = re.compile(r"!\[Figure \d+ \(page \d+\)\]\([^)\n]*\)")  # what insert_pdf_figures adds
SNAP_OVERLAP = 0.5  # a model's figure box sharing this much (see _overlap) with an embedded image is the image
WINDOW = 3  # an anchor is searched within this many times the PDF text of the pages since the last figure
NEAR = 1.5  # ... and a short one (fewer letters/digits than MIN_SKELETON) within this many
# ![alt](data:image/<type>;base64,<data>)
DATA_URI_IMG = re.compile(
    r"!\[(?P<alt>[^\]]*)\]\(\s*data:image/(?P<fmt>[\w.+-]+);base64,(?P<data>[A-Za-z0-9+/=\s]+?)\s*\)"
)


def to_png_bytes(raw: bytes, fmt: str) -> bytes:
    """Return PNG bytes, converting with Pillow when the source isn't already PNG."""
    if fmt.lower() == "png":
        return raw
    if Image is None:
        raise RuntimeError(f"Pillow is required to convert '{fmt}' images to PNG")
    with Image.open(io.BytesIO(raw)) as im:
        if im.mode not in ("RGB", "RGBA", "L", "LA", "P"):
            im = im.convert("RGBA")
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        return buf.getvalue()


def extract_data_uri_images(markdown: str, images_dir: Path, md_dir: Path) -> tuple[str, int]:
    """Replace base64 image URIs with relative links to PNG files saved in images_dir."""
    seen: dict[str, Path] = {}  # sha1 -> saved path (dedupe identical figures)
    counter = 0

    def replace(match: re.Match) -> str:
        nonlocal counter
        try:
            raw = base64.b64decode(re.sub(r"\s+", "", match["data"]), validate=True)
            png = to_png_bytes(raw, match["fmt"])
        except (binascii.Error, RuntimeError, OSError) as e:
            print(f"warning: skipping an image ({e})", file=sys.stderr)
            return match.group(0)

        digest = hashlib.sha1(png).hexdigest()
        path = seen.get(digest)
        if path is None:
            counter += 1
            images_dir.mkdir(parents=True, exist_ok=True)
            path = images_dir / f"fig_{counter:03d}.png"
            path.write_bytes(png)
            seen[digest] = path

        rel = quote(path.relative_to(md_dir).as_posix())
        alt = match["alt"] or path.stem
        return f"![{alt}]({rel})"

    return DATA_URI_IMG.sub(replace, markdown), counter


def raster_rects(page: pymupdf.Page) -> list[pymupdf.Rect]:
    rects = []
    for img in page.get_images(full=True):
        rects += [r for r in page.get_image_rects(img[0]) if r.width >= MIN_SIZE and r.height >= MIN_SIZE]
    return rects


def pixmap(page: pymupdf.Page, clip: pymupdf.Rect | None = None, dpi: int = 200) -> pymupdf.Pixmap:
    """Render the page (or an area of it), embedded pictures included. Some PDFs draw a picture under an empty
    clipping path (2013 Q7's choices A and D, the Q44 circuit, a 2014 code listing): MuPDF renders nothing there
    while other viewers show the picture. Such pictures are drawn again over a copy of the page."""
    hidden = [(img[0], r) for img in page.get_images(full=True) for r in page.get_image_rects(img[0])
              if r.width >= MIN_SIZE and r.height >= MIN_SIZE and page.get_pixmap(clip=r, dpi=36).is_unicolor]
    if not hidden:
        return page.get_pixmap(clip=clip, dpi=dpi)
    doc = pymupdf.open()
    doc.insert_pdf(page.parent, from_page=page.number, to_page=page.number)
    copy = doc[0]
    for xref, r in hidden:
        try:
            image = pymupdf.Pixmap(page.parent, xref)
            if image.colorspace and image.colorspace.n > 3:  # CMYK
                image = pymupdf.Pixmap(pymupdf.csRGB, image)
            copy.insert_image(r, pixmap=image, keep_proportion=False)
        except (RuntimeError, ValueError) as e:
            print(f"warning: page {page.number + 1}: picture {xref} not redrawn ({e})", file=sys.stderr)
    return copy.get_pixmap(clip=clip, dpi=dpi)


def _anchor_regex(text: str, n_words: int = 8) -> re.Pattern | None:
    words = text.split()[-n_words:]
    if not words:
        return None
    # whole words only: a short anchor ("Co") must not match inside another word ("Considere")
    start = r"(?<!\w)" if re.match(r"\w", words[0]) else ""
    end = r"(?!\w)" if re.search(r"\w$", words[-1]) else ""
    return re.compile(start + r"\s+".join(re.escape(w) for w in words) + end)


def _skeleton(text: str) -> tuple[str, list[int]]:
    """Letters and digits only, case- and accent-folded, with each one's index in `text`. The raw PDF block and
    its cleaned-up Markdown agree on these ("gráﬁco →R x2" and "gráfico → R x²" are both "graficorx2")."""
    chars, index = [], []
    for i, c in enumerate(text):
        for d in unicodedata.normalize("NFKD", c).casefold():
            if d.isalnum():
                chars.append(d)
                index.append(i)
    return "".join(chars), index


def _find_anchor(text: str, markdown: str, cursor: int, limit: int | None = None, near: int | None = None,
                 n_words: int = 8) -> int | None:
    """End of the block's last words in markdown[cursor:limit]: verbatim if possible, else by skeleton (the
    layout extractor rewrites ligatures, spacing, super/subscripts and question headers). A short anchor ("I.",
    "c)") is common, so it is only searched up to `near`."""
    anchor = _anchor_regex(text, n_words)
    if anchor is None:
        return None
    limit = len(markdown) if limit is None else min(limit, len(markdown))
    if near is not None and len(_skeleton(" ".join(text.split()[-n_words:]))[0]) < MIN_SKELETON:
        limit = min(limit, near)
    masked = FIGURE_LINK.sub(lambda m: " " * len(m[0]), markdown)  # links placed so far are not text
    if m := anchor.search(masked, cursor, limit):
        return m.end()
    md_words, index = _skeleton(masked)
    start, stop = bisect.bisect_left(index, cursor), bisect.bisect_left(index, limit)
    tail = text.split()[-n_words:]
    while tail:  # dropping leading words skips text the Markdown leaves out (area tags: "22. [FU] Observe ...")
        words, _ = _skeleton(fix_text(" ".join(tail)))
        if len(words) < MIN_SKELETON:
            return None  # too little to tell where it is
        if (at := md_words.find(words, start, stop)) != -1:
            return index[at + len(words) - 1] + 1
        tail = tail[1:]
    return None


def _lines(block: dict) -> list[tuple[str, float]]:
    """A text block's non-blank lines as (text, bottom)."""
    lines = [("".join(s["text"] for s in line["spans"]), line["bbox"][3]) for line in block["lines"]]
    return [(text, y1) for text, y1 in lines if text.strip()]


def _anchors(blocks: list[list[tuple[str, float]]], y: float) -> tuple[str, ...]:
    """Texts to anchor a figure at `y` after, best first: the lines above `y` of the closest block (a block can
    run past the figure's top, with text above and below it), then the closest block wholly above `y`. Blank lines
    don't count; on ties the first block wins."""
    def closest(candidates: list[list[tuple[str, float]]]) -> str | None:
        lines = max(candidates, key=lambda c: max(y1 for _, y1 in c), default=None)
        return "\n".join(text for text, _ in lines) if lines else None

    partial = [above for lines in blocks if (above := [(t, y1) for t, y1 in lines if y1 <= y])]
    whole = [lines for lines in blocks if lines and max(y1 for _, y1 in lines) <= y]
    return tuple(dict.fromkeys(a for a in (closest(partial), closest(whole)) if a))


def insert_pdf_figures(pdf: Path, markdown: str, images_dir: Path, md_dir: Path, prefix: str = "",
                       question: re.Pattern | None = None, move: bool = False) -> tuple[str, int]:
    """Render each embedded figure to PNG and insert a link after the text block above it.

    `prefix` keeps file names unique when several PDFs share one images folder. `question` matches a question's
    first line: a link never goes past the next one. With `move`, the links are in `markdown` already
    (`extract --figures-only`): those whose anchor is found move there, the others stay where they are."""
    doc = pymupdf.open(pdf)
    # pages are processed in order, so anchors are searched forward only, within the text of the pages since the
    # last figure placed (a short anchor like "c)" would otherwise match pages ahead)
    cursor, cursor_page = 0, 0
    page_chars = [len(page.get_text()) for page in doc]
    count = 0
    orphans: list[str] = []

    for page in doc:
        rects = raster_rects(page)
        if not rects:
            continue
        blocks = [_lines(b) for b in page.get_text("dict")["blocks"]
                  if b["type"] == 0 and b["bbox"][3] > HEADER_Y and b["bbox"][1] < FOOTER_Y]

        # group figures that share the same anchor text (e.g. side-by-side) so they stay together
        groups: dict[tuple[str, ...], list[str]] = {}
        for rect in sorted(rects, key=lambda r: (r.y0, r.x0)):
            count += 1
            images_dir.mkdir(parents=True, exist_ok=True)
            path = images_dir / f"{prefix}page_{page.number + 1:02d}_fig_{count:03d}.png"
            pixmap(page, rect).save(path)
            link =f"![Figure {count} (page {page.number + 1})]({quote(path.relative_to(md_dir).as_posix())})"
            groups.setdefault(_anchors(blocks, rect.y0 + 2), []).append(link)

        for anchors, links in groups.items():
            chars = sum(page_chars[cursor_page:page.number + 1])
            limit, near = cursor + WINDOW * chars, cursor + round(NEAR * chars)
            found = next((f for a in anchors if (f := _find_anchor(a, markdown, cursor, limit, near)) is not None), None)
            if move:
                links = [link for link in links if link in markdown]
            if found is None:
                if move:
                    print(f"warning: no anchor for {len(links)} figure(s) on page {page.number + 1}; left where they "
                          f"were", file=sys.stderr)
                    continue
                orphans += links
                print(f"warning: no anchor for {len(links)} figure(s) on page {page.number + 1}; appended at end", file=sys.stderr)
                continue
            for link in links if move else []:  # take it out of where it was; positions after it shift back
                m = re.search(r"\n*" + re.escape(link), markdown)
                found -= len(m[0]) if m.end() <= found else 0
                cursor -= len(m[0]) if m.end() <= cursor else 0
                markdown = markdown[:m.start()] + markdown[m.end():]
            end = markdown.find("\n\n", found)
            end = len(markdown) if end == -1 else end
            # MarkItDown text has few blank lines: if the paragraph runs into the next question, stop at the line
            cut = question is not None and question.search(markdown, found, end) is not None
            if cut:
                end = markdown.find("\n", found)
            markdown = f"{markdown[:end]}\n\n" + "\n\n".join(links) + ("\n" if cut else "") + markdown[end:]
            cursor, cursor_page = end, page.number

    if orphans:
        markdown += "\n\n" + "\n\n".join(orphans) + "\n"
    return markdown, count


def replace_pdf_figures(md_path: Path, pdf: Path, images_dir: Path, prefix: str = "",
                        question: re.Pattern | None = None) -> None:
    """Move the links insert_pdf_figures put in md_path to where it places them now, keeping the text, which may
    hold paid LLM fixes (`extract --figures-only`). A figure whose anchor isn't found (the text was rewritten)
    stays where it is. Left alone unless the file has one link per figure of the PDF."""
    markdown = md_path.read_text(encoding="utf-8")
    before = FIGURE_LINK.findall(markdown)
    n_pdf = sum(len(raster_rects(page)) for page in pymupdf.open(pdf))
    if len(before) != n_pdf:
        print(f"  {md_path.name}: {len(before)} figure link(s) for the PDF's {n_pdf} figure(s) (transcribed or edited "
              f"by hand?); left as is", file=sys.stderr)
        return
    text, _ = insert_pdf_figures(pdf, markdown, images_dir, md_path.parent, prefix, question, move=True)
    moved = sum(a != b for a, b in zip(_figure_contexts(markdown), _figure_contexts(text)))
    md_path.write_text(text, encoding="utf-8")
    print(f"  {md_path.name}: {moved} of {n_pdf} figure(s) moved", file=sys.stderr)


def _figure_contexts(markdown: str) -> list[tuple[str, str]]:
    """Each figure link with the text line before it, in figure order (to tell which ones moved)."""
    out = []
    for m in FIGURE_LINK.finditer(markdown):
        lines = [l for l in FIGURE_LINK.sub("", markdown[:m.start()]).splitlines() if l.strip()]
        out.append((m[0], lines[-1] if lines else ""))
    return sorted(out)




# "[FIGURE: x0, y0, x1, y1]" in thousandths of the page width/height, as asked of a vision model
FIGURE_BOX = re.compile(r"\[FIGURE:\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*\]")
BOX_PROMPT = ("Where the page has a figure, graph or diagram, write [FIGURE: x0, y0, x1, y1] on its own line, with "
              "the figure's bounding box in thousandths of the page width and height (0,0 = top-left corner, "
              "1000,1000 = bottom-right).")


def _overlap(a: pymupdf.Rect, b: pymupdf.Rect) -> float:
    """How much of the smaller rectangle the two share: 1 when one holds the other (a model's box shifted off the
    picture, or around part of it, still counts)."""
    inter = pymupdf.Rect(a) & b
    smaller = min(a.get_area(), b.get_area())
    return inter.get_area() / smaller if smaller and not inter.is_empty else 0.0


def box_rect(m: re.Match, page: pymupdf.Page) -> pymupdf.Rect:
    """A [FIGURE: x0, y0, x1, y1] marker's box (thousandths of the page) in page coordinates."""
    x0, y0, x1, y1 = (float(v) / 1000 for v in m.groups())
    return pymupdf.Rect(x0 * page.rect.width, y0 * page.rect.height, x1 * page.rect.width, y1 * page.rect.height)


def box_marker(rect: pymupdf.Rect, page: pymupdf.Page) -> str:
    """The [FIGURE: ...] marker for a rectangle of the page."""
    w, h = page.rect.width, page.rect.height
    return f"[FIGURE: {rect.x0 / w * 1000:.0f}, {rect.y0 / h * 1000:.0f}, {rect.x1 / w * 1000:.0f}, {rect.y1 / h * 1000:.0f}]"


def snap_target(box: pymupdf.Rect, rects: list[pymupdf.Rect]) -> pymupdf.Rect | None:
    """The rectangle (an embedded image) a model's figure box stands for: the one it mostly overlaps."""
    best = max(rects, key=lambda r: _overlap(box, r), default=None)
    return best if best is not None and _overlap(box, best) >= SNAP_OVERLAP else None


def crop_figure_boxes(text: str, page: pymupdf.Page, images_dir: Path, md_dir: Path, prefix: str = "",
                      snap: list[pymupdf.Rect] = ()) -> tuple[str, int]:
    """Replace [FIGURE: x0, y0, x1, y1] markers with PNG crops of the page (with a small margin, since model
    boxes are approximate). An unusable box falls back to the whole page, so no figure is lost. A box that
    mostly overlaps one of the `snap` rectangles (the page's embedded images) is cropped to it exactly, once: a
    second box on the same image (a picture boxed in two parts) is dropped."""
    count = 0
    used: list[pymupdf.Rect] = []

    def crop(m: re.Match) -> str:
        nonlocal count
        if (target := snap_target(box_rect(m, page), snap)) is not None:
            if target in used:
                return ""
            used.append(target)
        count += 1
        w, h = page.rect.width, page.rect.height
        x0, y0, x1, y1 = (float(v) / 1000 for v in m.groups())
        pad = 0.02
        rect = pymupdf.Rect(max(0, x0 - pad) * w, max(0, y0 - pad) * h, min(1, x1 + pad) * w, min(1, y1 + pad) * h)
        rect = target or rect
        caption = f"Figure {count} (page {page.number + 1})"
        if rect.is_empty or rect.width < 20 or rect.height < 20:
            rect, caption = page.rect, f"Page {page.number + 1} (figure box unusable; crop by hand)"
        images_dir.mkdir(parents=True, exist_ok=True)
        path = images_dir / f"{prefix}page_{page.number + 1:02d}_fig_{count:02d}.png"
        pixmap(page, rect).save(path)
        return f"![{caption}]({quote(path.relative_to(md_dir).as_posix())})"

    return FIGURE_BOX.sub(crop, text), count
