"""Figures: save embedded PDF images (and base64 images in markdown) as PNG files linked from the text."""
import base64
import binascii
import hashlib
import io
import re
import sys
from pathlib import Path
from urllib.parse import quote

import pymupdf

try:
    from PIL import Image
except ImportError:  # Pillow only needed for non-PNG sources
    Image = None

MIN_SIZE = 40  # ignore images smaller than this (pt): logos, bullets
HEADER_Y, FOOTER_Y = 50, 800  # blocks ending above / starting below these (pt) are page header/footer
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


def _anchor_regex(text: str, n_words: int = 8) -> re.Pattern | None:
    words = text.split()[-n_words:]
    if not words:
        return None
    return re.compile(r"\s+".join(re.escape(w) for w in words))


def insert_pdf_figures(pdf: Path, markdown: str, images_dir: Path, md_dir: Path,
                       prefix: str = "") -> tuple[str, int]:
    """Render each embedded figure to PNG and insert a link after the text block above it.

    `prefix` keeps file names unique when several PDFs share one images folder."""
    doc = pymupdf.open(pdf)
    cursor = 0  # pages are processed in order, so anchors are searched forward only
    count = 0
    orphans: list[str] = []

    for page in doc:
        rects = raster_rects(page)
        if not rects:
            continue
        blocks = [b for b in page.get_text("blocks") if b[6] == 0 and b[3] > HEADER_Y and b[1] < FOOTER_Y]

        # group figures that share the same anchor block (e.g. side-by-side) so they stay together
        groups: dict[int | None, list[str]] = {}
        for rect in sorted(rects, key=lambda r: (r.y0, r.x0)):
            count += 1
            images_dir.mkdir(parents=True, exist_ok=True)
            path = images_dir / f"{prefix}page_{page.number + 1:02d}_fig_{count:03d}.png"
            page.get_pixmap(clip=rect, dpi=200).save(path)
            link = f"![Figure {count} (page {page.number + 1})]({quote(path.relative_to(md_dir).as_posix())})"
            above = [i for i, b in enumerate(blocks) if b[3] <= rect.y0 + 2]
            groups.setdefault(max(above, key=lambda i: blocks[i][3]) if above else None, []).append(link)

        for idx, links in groups.items():
            anchor = _anchor_regex(blocks[idx][4]) if idx is not None else None
            m = anchor.search(markdown, cursor) if anchor else None
            if m is None:
                orphans += links
                print(f"warning: no anchor for {len(links)} figure(s) on page {page.number + 1}; appended at end", file=sys.stderr)
                continue
            end = markdown.find("\n\n", m.end())
            end = len(markdown) if end == -1 else end
            markdown = f"{markdown[:end]}\n\n" + "\n\n".join(links) + markdown[end:]
            cursor = end

    if orphans:
        markdown += "\n\n" + "\n\n".join(orphans) + "\n"
    return markdown, count


def fill_figure_markers(text: str, doc: pymupdf.Document, images_dir: Path, prefix: str, marker: str) -> str:
    """Replace `marker` placeholders (from an LLM transcription) with the document's figures in reading order;
    figures left over are appended at the end."""
    figures = []
    for page in doc:
        for rect in raster_rects(page):
            images_dir.mkdir(parents=True, exist_ok=True)
            path = images_dir / f"{prefix}page_{page.number + 1:02d}_fig_{len(figures) + 1:03d}.png"
            page.get_pixmap(clip=rect, dpi=200).save(path)
            figures.append(f"![Figure (page {page.number + 1})]({images_dir.name}/{path.name})")
    text = re.sub(re.escape(marker), lambda m: figures.pop(0) if figures else f"{marker} (figure not found)", text)
    return text + "".join(f"\n\n{f}" for f in figures)


# "[FIGURE: x0, y0, x1, y1]" in thousandths of the page width/height, as asked of a vision model
FIGURE_BOX = re.compile(r"\[FIGURE:\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*\]")
BOX_PROMPT = ("Where the page has a figure, graph or diagram, write [FIGURE: x0, y0, x1, y1] on its own line, with "
              "the figure's bounding box in thousandths of the page width and height (0,0 = top-left corner, "
              "1000,1000 = bottom-right).")


def crop_figure_boxes(text: str, page: pymupdf.Page, images_dir: Path, md_dir: Path, prefix: str = "") -> tuple[str, int]:
    """Replace [FIGURE: x0, y0, x1, y1] markers with PNG crops of the page (with a small margin, since model
    boxes are approximate). An unusable box falls back to the whole page, so no figure is lost."""
    count = 0

    def crop(m: re.Match) -> str:
        nonlocal count
        count += 1
        w, h = page.rect.width, page.rect.height
        x0, y0, x1, y1 = (float(v) / 1000 for v in m.groups())
        pad = 0.02
        rect = pymupdf.Rect(max(0, x0 - pad) * w, max(0, y0 - pad) * h, min(1, x1 + pad) * w, min(1, y1 + pad) * h)
        caption = f"Figure {count} (page {page.number + 1})"
        if rect.is_empty or rect.width < 20 or rect.height < 20:
            rect, caption = page.rect, f"Page {page.number + 1} (figure box unusable; crop by hand)"
        images_dir.mkdir(parents=True, exist_ok=True)
        path = images_dir / f"{prefix}page_{page.number + 1:02d}_fig_{count:02d}.png"
        page.get_pixmap(clip=rect, dpi=200).save(path)
        return f"![{caption}]({quote(path.relative_to(md_dir).as_posix())})"

    return FIGURE_BOX.sub(crop, text), count
