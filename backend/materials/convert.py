"""A teacher's Word document (.docx) -> the chapters of a material, in the Markdown the app renders
(frontend components/Markdown.tsx).

- Chapters: each Word "Heading 1" paragraph starts one (the reading sections). What comes before the first
  (the cover, Word's table of contents) is left out, with a warning; the app draws its own table of contents.
- Inside a chapter, "Heading 2" and below become Markdown headings; paragraphs, bold, italics, underlines, colors,
  highlights, links, lists, tables and images go through the same HTML -> Markdown conversion as Anki cards
  (`html_to_markdown`), so colors map to the app's small palette, drawn in both themes, and tables become GFM
  tables (a header row in a dark fill, or marked "repeat as header row", is the table's header).
- Images are kept by name and linked as `img/<name>`; the API turns that into the image's protected URL.

The file comes from an upload: it is checked like an Anki package (size, entries, compression) and an XML part
with a DOCTYPE is refused (no entity tricks); only PNG, JPEG, GIF and WebP images are kept.
"""
import io
import re
import zipfile
from dataclasses import dataclass, field
from html import escape, unescape
from xml.etree import ElementTree as ET

from django.utils.text import slugify
from django.utils.translation import gettext as _

from ingest.sources.anki_cards.apkg import html_to_markdown

MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_UNPACKED_BYTES = 300 * 1024 * 1024
MAX_ENTRIES = 5_000
MAX_RATIO = 200
IMAGE_FORMATS = {"PNG": "png", "JPEG": "jpg", "GIF": "gif", "WEBP": "webp"}

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
# Word's highlight names, as CSS colors (the palette mapping picks the nearest highlight)
HIGHLIGHTS = {"yellow": "#ffff00", "green": "#00ff00", "cyan": "#00ffff", "magenta": "#ff00ff", "blue": "#0000ff",
              "red": "#ff0000", "darkBlue": "#00008b", "darkCyan": "#008b8b", "darkGreen": "#006400",
              "darkMagenta": "#8b008b", "darkRed": "#8b0000", "darkYellow": "#808000", "darkGray": "#a9a9a9",
              "lightGray": "#d3d3d3"}
SKIPPED = {"del", "moveFrom", "pPr", "rPr", "proofErr", "bookmarkStart", "bookmarkEnd", "commentRangeStart",
           "commentRangeEnd", "permStart", "permEnd", "sdtPr", "sdtEndPr"}


class ConvertError(Exception):
    """The file can't become a material; the message says why, in the user's language."""


@dataclass
class Chapter:
    title: str
    key: str  # unique in the material, from the title: a reading position follows it across versions
    body: str  # Markdown; images as img/<name>
    words: int
    headings: list[str] = field(default_factory=list)  # its Heading 2 titles, for the outline


@dataclass
class Converted:
    chapters: list[Chapter]
    images: dict[str, bytes]  # name -> file, only those the chapters use
    warnings: list[str]

    @property
    def words(self) -> int:
        return sum(c.words for c in self.chapters)


def check(data: bytes) -> None:
    """Refuse anything that isn't a reasonable .docx, before reading it."""
    if len(data) > MAX_UPLOAD_BYTES:
        raise ConvertError(_("The file is larger than %(mb)d MB.") % {"mb": MAX_UPLOAD_BYTES // 2**20})
    if not zipfile.is_zipfile(io.BytesIO(data)):
        raise ConvertError(_("This is not a Word document (.docx): save it as .docx in Word."))
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        entries = z.infolist()
        if len(entries) > MAX_ENTRIES:
            raise ConvertError(_("The document has too many parts."))
        if sum(e.file_size for e in entries) > MAX_UNPACKED_BYTES:
            raise ConvertError(_("The document unpacks to more than %(mb)d MB.") % {"mb": MAX_UNPACKED_BYTES // 2**20})
        if any(e.compress_size and e.file_size / e.compress_size > MAX_RATIO for e in entries):
            raise ConvertError(_("The document has a suspiciously compressed part."))
        if "word/document.xml" not in z.namelist():
            raise ConvertError(_("This is not a Word document (.docx): save it as .docx in Word."))


def _xml(z: zipfile.ZipFile, name: str) -> ET.Element | None:
    if name not in z.namelist():
        return None
    data = z.read(name)
    if b"<!DOCTYPE" in data[:2048].upper() or b"<!ENTITY" in data.upper():
        raise ConvertError(_("This is not a Word document (.docx): save it as .docx in Word."))
    return ET.fromstring(data)


def _local(el: ET.Element) -> str:
    return el.tag.rsplit("}", 1)[-1]


def _on(el: ET.Element | None) -> bool:
    """A toggle property (<w:b/>, <w:b w:val="0"/>)."""
    return el is not None and el.get(W + "val", "true").lower() not in ("0", "false", "off", "none")


def _hex(value: str | None) -> str | None:
    return f"#{value.lower()}" if value and re.fullmatch(r"[0-9A-Fa-f]{6}", value) else None


def _dark(fill: str | None) -> bool:
    """A cell fill dark enough to be a header (white text on it)."""
    if not (h := _hex(fill)):
        return False
    r, g, b = (int(h[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b < 110


class _Document:
    def __init__(self, data: bytes):
        self.zip = zipfile.ZipFile(io.BytesIO(data))
        self.styles: dict[str, str] = {}  # styleId -> name ("heading 1")
        if (styles := _xml(self.zip, "word/styles.xml")) is not None:
            for s in styles.iter(W + "style"):
                name = s.find(W + "name")
                self.styles[s.get(W + "styleId", "")] = (name.get(W + "val", "") if name is not None else "").lower()
        self.rels: dict[str, tuple[str, bool]] = {}  # rId -> (target, external)
        if (rels := _xml(self.zip, "word/_rels/document.xml.rels")) is not None:
            for r in rels.iter(REL + "Relationship"):
                self.rels[r.get("Id", "")] = (r.get("Target", ""), r.get("TargetMode") == "External")
        self.ordered: dict[tuple[str, str], bool] = {}  # (numId, level) -> numbered (else bullets)
        if (numbering := _xml(self.zip, "word/numbering.xml")) is not None:
            abstract = {a.get(W + "abstractNumId"): a for a in numbering.iter(W + "abstractNum")}
            for num in numbering.iter(W + "num"):
                ref = num.find(W + "abstractNumId")
                for lvl in abstract.get(ref.get(W + "val") if ref is not None else None, []):
                    if _local(lvl) == "lvl":
                        fmt = lvl.find(W + "numFmt")
                        self.ordered[(num.get(W + "numId"), lvl.get(W + "ilvl"))] = (
                            fmt is not None and fmt.get(W + "val") not in ("bullet", "none"))
        self.images: dict[str, bytes] = {}  # names used so far -> file
        self.skipped_images = 0
        self.words = 0

    # --- inline content ------------------------------------------------------------------------------------
    def inline(self, el: ET.Element) -> str:
        out = []
        for child in el:
            tag = _local(child)
            if tag in SKIPPED:
                continue
            if tag == "r":
                out.append(self.run(child))
            elif tag == "hyperlink":
                inner = self.inline(child)
                target, external = self.rels.get(child.get(R + "id", ""), ("", False))
                if external and re.match(r"https?://", target):
                    out.append(f'<a href="{escape(target)}">{inner}</a>')
                else:  # a link inside the document (its table of contents): just the text
                    out.append(inner)
            else:  # inserted text, smart tags, fields, content controls: their runs count
                out.append(self.inline(child))
        return "".join(out)

    def run(self, r: ET.Element) -> str:
        parts = []
        for child in r:
            tag = _local(child)
            if tag == "t":
                text = child.text or ""
                self.words += len(text.split())
                parts.append(escape(text, quote=False))
            elif tag in ("tab", "ptab"):
                parts.append(" ")
            elif tag in ("br", "cr"):
                if child.get(W + "type") not in ("page", "column"):
                    parts.append("<br>")
            elif tag == "noBreakHyphen":
                parts.append("-")
            elif tag == "drawing":
                parts.append(self.drawing(child))
            elif tag == "pict":
                self.skipped_images += 1
        html = "".join(parts)
        if not html:
            return ""
        props = r.find(W + "rPr")
        if props is None:
            return html
        style = []
        if (color := props.find(W + "color")) is not None and (h := _hex(color.get(W + "val"))):
            style.append(f"color:{h}")
        if (mark := props.find(W + "highlight")) is not None and mark.get(W + "val") in HIGHLIGHTS:
            style.append(f"background-color:{HIGHLIGHTS[mark.get(W + 'val')]}")
        elif (shade := props.find(W + "shd")) is not None and (h := _hex(shade.get(W + "fill"))):
            style.append(f"background-color:{h}")
        if style:
            html = f'<span style="{";".join(style)}">{html}</span>'
        if (u := props.find(W + "u")) is not None and u.get(W + "val", "single") != "none":
            html = f"<u>{html}</u>"
        if (align := props.find(W + "vertAlign")) is not None and align.get(W + "val") == "superscript":
            html = f"<sup>{html}</sup>"
        if _on(props.find(W + "i")):
            html = f"<i>{html}</i>"
        if _on(props.find(W + "b")):
            html = f"<b>{html}</b>"
        return html

    def drawing(self, drawing: ET.Element) -> str:
        blip = next(drawing.iter(A + "blip"), None)
        target, external = self.rels.get(blip.get(R + "embed", "") if blip is not None else "", ("", True))
        path = "word/" + target.lstrip("/").removeprefix("word/")
        if external or path not in self.zip.namelist():
            self.skipped_images += 1
            return ""
        from PIL import Image

        data = self.zip.read(path)
        try:
            with Image.open(io.BytesIO(data)) as image:
                kind = IMAGE_FORMATS.get(image.format or "")
                image.verify()
        except Exception:
            kind = None
        if kind is None:  # EMF, WMF, SVG, or not an image: not shown in a browser
            self.skipped_images += 1
            return ""
        name = f"{slugify(path.rsplit('/', 1)[-1].rsplit('.', 1)[0]) or 'image'}.{kind}"
        self.images[name] = data
        return f'<img src="{name}">'

    # --- blocks --------------------------------------------------------------------------------------------
    def style(self, p: ET.Element) -> str:
        props = p.find(W + "pPr")
        sid = props.find(W + "pStyle") if props is not None else None
        name = self.styles.get(sid.get(W + "val", ""), "") if sid is not None else ""
        if not name.startswith("heading") and props is not None and (lvl := props.find(W + "outlineLvl")) is not None:
            name = f"heading {int(lvl.get(W + 'val', '9')) + 1}"
        return name

    def list_kind(self, p: ET.Element) -> str | None:
        num = p.find(f"{W}pPr/{W}numPr")
        if num is None or (nid := num.find(W + "numId")) is None or nid.get(W + "val") == "0":
            return None
        lvl = num.find(W + "ilvl")
        return "ol" if self.ordered.get((nid.get(W + "val"), lvl.get(W + "val") if lvl is not None else "0")) else "ul"

    def table(self, tbl: ET.Element) -> str:
        rows = []
        for i, tr in enumerate(tbl.findall(W + "tr")):
            cells = tr.findall(W + "tc")
            fills = [tc.find(f"{W}tcPr/{W}shd") for tc in cells]
            header = _on(tr.find(f"{W}trPr/{W}tblHeader")) or (
                i == 0 and bool(cells) and all(_dark(f.get(W + "fill") if f is not None else None) for f in fills))
            tag = "th" if header else "td"
            html = []
            for tc in cells:
                merge = tc.find(f"{W}tcPr/{W}vMerge")
                content = "" if merge is not None and merge.get(W + "val", "continue") == "continue" else (
                    "".join(self.cell_block(b) for b in tc))
                span = tc.find(f"{W}tcPr/{W}gridSpan")
                html.append(f"<{tag}>{content}</{tag}>")
                html += [f"<{tag}></{tag}>"] * (int(span.get(W + "val", "1")) - 1 if span is not None else 0)
            rows.append(f"<tr>{''.join(html)}</tr>")
        return f"<table>{''.join(rows)}</table>"

    def cell_block(self, el: ET.Element) -> str:
        tag = _local(el)
        if tag == "p":
            return f"<p>{self.inline(el)}</p>"
        if tag == "tbl":
            return self.table(el)
        if tag == "sdt" and (content := el.find(W + "sdtContent")) is not None:
            return "".join(self.cell_block(b) for b in content)
        return ""


def _is_toc(sdt: ET.Element) -> bool:
    gallery = sdt.find(f"{W}sdtPr/{W}docPartObj/{W}docPartGallery")
    return gallery is not None and "contents" in gallery.get(W + "val", "").lower()


def _blocks(body: ET.Element):
    """The body's paragraphs and tables in order, through content controls; Word's table of contents skipped."""
    for el in body:
        tag = _local(el)
        if tag in ("p", "tbl"):
            yield el
        elif tag == "sdt" and not _is_toc(el) and (content := el.find(W + "sdtContent")) is not None:
            yield from _blocks(content)


def _heading_markdown(text: str, level: int) -> str:
    return "#" * min(level, 3) + " " + re.sub(r"([\\`*_\[\]<>])", r"\\\1", text)


def convert(data: bytes) -> Converted:
    """The chapters of a .docx; raises ConvertError when the file isn't one, or has no chapter headings."""
    check(data)
    doc = _Document(data)
    root = _xml(doc.zip, "word/document.xml")
    body = root.find(W + "body") if root is not None else None
    if body is None:
        raise ConvertError(_("This is not a Word document (.docx): save it as .docx in Word."))

    chapters: list[dict] = []
    before = 0  # blocks with content before the first chapter (the cover)
    pending: list[tuple[str, str]] = []  # list items waiting for their group: (ul|ol, html)

    def add(markdown: str):
        if markdown.strip() and chapters:
            chapters[-1]["parts"].append(markdown)

    def flush_list():
        if pending:
            kind = pending[0][0]
            html = f"<{kind}>" + "".join(f"<li>{item}</li>" for _, item in pending) + f"</{kind}>"
            pending.clear()
            add(html_to_markdown(html, image=_image_link))

    for el in _blocks(body):
        if _local(el) == "tbl":
            flush_list()
            words = doc.words
            html = doc.table(el)
            if chapters:
                add(html_to_markdown(html, image=_image_link))
            elif doc.words > words:
                before += 1
            continue
        style = doc.style(el)
        if style.startswith("toc"):
            continue
        level = int(m[1]) if (m := re.fullmatch(r"heading (\d)", style)) else None
        if level is not None:
            flush_list()
            words = doc.words
            text = unescape(" ".join(re.sub(r"<[^>]+>", "", doc.inline(el)).split()))
            if not text:
                doc.words = words
                continue
            if level == 1:
                chapters.append({"title": text, "parts": [], "headings": []})
            elif chapters:
                chapters[-1]["parts"].append(_heading_markdown(text, level))
                if level == 2:
                    chapters[-1]["headings"].append(text)
            continue
        words, images = doc.words, len(doc.images)
        html = doc.inline(el)
        if not chapters:
            if doc.words > words or len(doc.images) > images:
                before += 1
            continue
        if (kind := doc.list_kind(el)) is not None:
            if pending and pending[0][0] != kind:
                flush_list()
            pending.append((kind, html))
            continue
        flush_list()
        add(html_to_markdown(f"<p>{html}</p>", image=_image_link))
    flush_list()

    if not chapters:
        raise ConvertError(_("No chapters found: give each chapter's title Word's \"Heading 1\" style."))
    used = set()
    result = []
    for c in chapters:
        key = base = slugify(c["title"])[:60] or "capitulo"
        n = 2
        while key in used:
            key, n = f"{base}-{n}", n + 1
        used.add(key)
        body = "\n\n".join(c["parts"])
        result.append(Chapter(title=c["title"], key=key, body=body, words=count_words(c["title"] + " " + body),
                              headings=c["headings"]))
    body_text = "\n".join(c.body for c in result)
    images = {name: blob for name, blob in doc.images.items() if f"img/{name})" in body_text}
    warnings = []
    if before:
        warnings.append(_("%(n)d paragraphs or tables before the first chapter (the cover) were left out.")
                        % {"n": before})
    if doc.skipped_images:
        warnings.append(_("%(n)d images in a format browsers don't show were left out: use PNG or JPEG.")
                        % {"n": doc.skipped_images})
    return Converted(chapters=result, images=images, warnings=warnings)


def count_words(markdown: str) -> int:
    """The words a reader reads: letters only (numbers, markup and the targets of links and images aside)."""
    text = re.sub(r"\]\([^)]*\)|<[^>]+>", " ", markdown)
    return len(re.findall(r"[^\W\d_]+(?:['’-][^\W\d_]+)*", text))


def _image_link(src: str) -> str | None:
    return f"img/{src}" if re.fullmatch(r"[\w.-]+", src) else None
