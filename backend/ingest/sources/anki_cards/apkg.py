"""Read Anki packages (.apkg): notes with their fields by name, the deck of each note, media files; and turn the
fields' HTML into the Markdown the app renders."""
import json
import re
import sqlite3
import tempfile
import zipfile
from dataclasses import dataclass
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable


class PackageError(RuntimeError):
    pass


@dataclass
class Note:
    id: int  # creation time in ms: new notes sort after old ones
    guid: str
    note_type: str
    fields: dict[str, str]  # field name -> HTML
    deck: str  # full name, parts separated by "::"
    tags: list[str]


class Package:
    def __init__(self, path: Path):
        self.path = path
        self.zip = zipfile.ZipFile(path)
        names = set(self.zip.namelist())
        # collection.anki2 is a stub ("update Anki") when the export also has anki21b; anki21b is zstd-compressed
        collection = next((n for n in ("collection.anki21", "collection.anki2") if n in names), None)
        if collection is None or (collection == "collection.anki2" and "collection.anki21b" in names):
            raise PackageError(f"{path.name}: only the new collection format (anki21b) is inside; re-export the deck "
                               "in Anki with 'Support older Anki versions' checked")
        try:
            self.media_names = json.loads(self.zip.read("media")) if "media" in names else {}
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise PackageError(f"{path.name}: unreadable media list (new format); re-export with "
                               "'Support older Anki versions' checked") from None
        self.notes = self._read_notes(self.zip.read(collection))

    @staticmethod
    def _read_notes(data: bytes) -> list[Note]:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "collection.sqlite"
            db_path.write_bytes(data)
            db = sqlite3.connect(db_path)
            try:
                models, decks = _note_types(db), _decks(db)
                deck_of = {}
                for nid, did, odid in db.execute("SELECT nid, did, odid FROM cards ORDER BY nid, ord"):
                    deck_of.setdefault(nid, odid or did)  # odid: home deck of a card sitting in a filtered deck
                notes = []
                for nid, guid, mid, tags, flds in db.execute("SELECT id, guid, mid, tags, flds FROM notes ORDER BY id"):
                    name, field_names = models.get(mid, (str(mid), []))
                    values = flds.split("\x1f")
                    fields = {f: values[i] if i < len(values) else "" for i, f in enumerate(field_names)}
                    notes.append(Note(nid, guid, name, fields, decks.get(deck_of.get(nid), ""), tags.split()))
                return notes
            finally:
                db.close()

    def media(self, name: str) -> bytes | None:
        """Contents of a media file by the name the notes use (stored in the zip under a number)."""
        number = next((k for k, v in self.media_names.items() if v == name), None)
        return self.zip.read(number) if number is not None and number in self.zip.namelist() else None


def _note_types(db: sqlite3.Connection) -> dict[int, tuple[str, list[str]]]:
    """note type id -> (name, field names in order). Schema 11 keeps them as JSON in `col`; newer ones in tables."""
    raw = db.execute("SELECT models FROM col").fetchone()[0]
    if raw and raw.strip() not in ("", "{}"):
        return {int(k): (m["name"], [f["name"] for f in sorted(m["flds"], key=lambda f: f["ord"])])
                for k, m in json.loads(raw).items()}
    fields: dict[int, list[str]] = {}
    for ntid, name in db.execute("SELECT ntid, name FROM fields ORDER BY ntid, ord"):
        fields.setdefault(ntid, []).append(name)
    return {ntid: (name, fields.get(ntid, [])) for ntid, name in db.execute("SELECT id, name FROM notetypes")}


def _decks(db: sqlite3.Connection) -> dict[int, str]:
    raw = db.execute("SELECT decks FROM col").fetchone()[0]
    if raw and raw.strip() not in ("", "{}"):
        return {int(k): d["name"] for k, d in json.loads(raw).items()}
    return {did: name.replace("\x1f", "::") for did, name in db.execute("SELECT id, name FROM decks")}


# --- HTML -> Markdown ------------------------------------------------------------------------------------------
# Anki fields are HTML from its editor: <div>/<br> lines, <b>/<i> (also as inline styles), colors and highlights
# (dropped), lists, links, <sup>, tables, <img src="file in the package">. Each line becomes a paragraph; a table
# becomes a GFM table, or a quote when it has one column (a box around a note).
BOLD_ON, BOLD_OFF, ITALIC_ON, ITALIC_OFF = "\x01", "\x02", "\x03", "\x04"
BLOCK = "\x05"  # around the index of a rendered table, which skips the line/paragraph processing
# A GFM table cell is one line: its lines are joined with U+2028 (LINE SEPARATOR), which the frontend renders as
# line breaks in table cells (CELL_BREAK in frontend/src/lib/markdown.ts). The spaces let "**a:**" close.
CELL_BREAK = "   "
BLOCKS = {"div", "p", "li", "ul", "ol", "blockquote", "h1", "h2", "h3", "h4", "h5", "h6", "hr", "caption"}
VOID = {"br", "img", "hr", "input", "meta", "link", "wbr", "col", "area", "source"}
SKIP = {"style", "script", "head", "title"}
ORDINALS = {"o": "º", "a": "ª", "º": "º", "ª": "ª"}  # art. 1<sup>o</sup>
SUPERSCRIPT = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
MARKS = re.compile(f"[{BOLD_ON}-{ITALIC_OFF}]")


class _Converter(HTMLParser):
    def __init__(self, image: Callable[[str], str | None], in_cell: bool = False):
        super().__init__(convert_charrefs=True)
        self.image = image
        self.in_cell = in_cell  # converting a table cell: tables nested in it become plain lines
        self.out: list[str] = []
        # open tags: (tag, marks it switched on, position in out where it started, attributes)
        self.stack: list[tuple[str, list[str], int, dict]] = []
        self.depth = {BOLD_ON: 0, ITALIC_ON: 0}
        self.skipping = 0
        self.lists: list[list] = []  # open <ul>/<ol>: [tag, items so far]
        self.blocks: list[str] = []  # rendered tables, referenced from out as BLOCK<index>BLOCK
        self.table: list[str] | None = None  # raw HTML of the table being read
        self.table_depth = 0

    def handle_starttag(self, tag, attrs):
        if self.table is not None:  # inside a table: keep its HTML, rendered at </table>
            self.table.append(self.get_starttag_text())
            self.table_depth += tag == "table"
            return
        if tag == "table":
            self.table, self.table_depth = [self.get_starttag_text()], 1
            return
        attrs = dict(attrs)
        if tag in SKIP:
            self.skipping += 1
            return
        if tag == "br":
            self.out.append("\n")
        elif tag == "img":
            target = self.image(attrs.get("src") or "")
            self.out.append(f"\n![]({target})\n" if target else f" [imagem não encontrada: {attrs.get('src')}] ")
        elif tag == "li":
            if self.lists and self.lists[-1][0] == "ol":
                self.lists[-1][1] += 1
                self.out.append(f"\n{self.lists[-1][1]}. ")
            else:
                self.out.append("\n- ")
        elif tag in BLOCKS:
            self.out.append("\n")
        if tag in VOID:
            return
        if tag in ("ul", "ol"):
            self.lists.append([tag, 0])
        style = re.sub(r"\s+", "", (attrs.get("style") or "").lower())
        marks = []
        if tag in ("b", "strong") or re.search(r"font-weight:(bold|[6-9]00)", style):
            marks.append(BOLD_ON)
        if tag in ("i", "em") or "font-style:italic" in style:
            marks.append(ITALIC_ON)
        start = len(self.out)
        for m in marks:
            if self.depth[m] == 0:
                self.out.append(m)
            self.depth[m] += 1
        self.stack.append((tag, marks, start, attrs))

    def handle_endtag(self, tag):
        if self.table is not None:
            if tag == "table":
                self.table_depth -= 1
            if tag not in VOID:
                self.table.append(f"</{tag}>")
            if self.table_depth == 0:
                html, self.table = "".join(self.table), None
                self._table(html)
            return
        if tag in SKIP:
            self.skipping = max(0, self.skipping - 1)
            return
        if tag in VOID or not any(t == tag for t, *_ in self.stack):
            return  # stray end tag
        while self.stack:  # also closes tags left open inside this one
            t, marks, start, attrs = self.stack.pop()
            for m in reversed(marks):
                self.depth[m] -= 1
                if self.depth[m] == 0:
                    self.out.append(chr(ord(m) + 1))
            if t == "sup":
                self._sup(start)
            elif t == "a":
                self._link(start, attrs.get("href") or "")
            elif t in ("ul", "ol") and self.lists:
                self.lists.pop()
            if t == tag:
                break
        if tag in BLOCKS:
            self.out.append("\n")

    def handle_data(self, data):
        if self.table is not None:
            self.table.append(escape(data, quote=False))
        elif not self.skipping:
            data = re.sub(r"[\x00-\x08]", "", data.replace("\xa0", " "))
            self.out.append(re.sub(r"\s+", " ", data).replace("*", r"\*").replace("<", r"\<"))

    def _sup(self, start: int) -> None:
        """Ordinals and exponents as characters ("1º", "10²"); anything longer (a table's source) in italics."""
        text = "".join(self.out[start:])
        plain = text.strip()
        if MARKS.search(text) or not plain:
            return
        if plain in ORDINALS or plain.isdigit():
            self.out[start:] = [text.replace(plain, ORDINALS.get(plain) or plain.translate(SUPERSCRIPT))]
        elif not self.depth[ITALIC_ON]:
            self.out[start:] = [ITALIC_ON, text, ITALIC_OFF]

    def _link(self, start: int, href: str) -> None:
        """Web links stay links ("[Lei nº 9.503](https://www.planalto.gov.br/...)"); anything else is just text."""
        text = "".join(self.out[start:])
        balanced = all(text.count(m) == text.count(chr(ord(m) + 1)) for m in (BOLD_ON, ITALIC_ON))
        if not re.match(r"https?://", href) or not text.strip() or "\n" in text or BLOCK in text or not balanced:
            return
        url = href.strip().replace(" ", "%20").replace("(", "%28").replace(")", "%29")
        inner = text.strip().replace("[", r"\[").replace("]", r"\]")
        lead, trail = text[:len(text) - len(text.lstrip())], text[len(text.rstrip()):]
        self.out[start:] = [f"{lead}[{inner}]({url}){trail}"]

    def _table(self, html: str) -> None:
        rows = [[(header, html_to_markdown(cell, self.image, in_cell=True)) for header, cell in row]
                for row in _table_rows(html)]
        rows = [row for row in rows if any(text for _, text in row)]
        if not rows:
            return
        if self.in_cell:  # no tables inside table cells in Markdown: one line per row
            self.out += [f"\n{' — '.join(t.replace(chr(10) * 2, ' ') for _, t in row if t)}\n" for row in rows]
            return
        self.blocks.append(_render_table(rows))
        self.out.append(f"\n{BLOCK}{len(self.blocks) - 1}{BLOCK}\n")

    def markdown(self) -> str:
        if self.table is not None:  # unclosed table at the end
            html, self.table = "".join(self.table), None
            self._table(html)
        self.out += [chr(ord(m) + 1) for m, d in self.depth.items() if d]  # unclosed at the end
        return _finish("".join(self.out), self.blocks)


def _table_rows(html: str) -> list[list[tuple[bool, str]]]:
    """The rows of one table as [(is header cell, cell HTML)]; tables nested in a cell stay in its HTML."""
    rows: list[list[tuple[bool, str]]] = []
    cell: list[str] | None = None
    state = {"depth": 0, "thead": False, "header": False}

    def close_cell():
        nonlocal cell
        if cell is not None:
            if not rows:
                rows.append([])
            rows[-1].append((state["header"], "".join(cell)))
            cell = None

    class Rows(HTMLParser):
        def handle_starttag(self, tag, attrs):
            nonlocal cell
            if tag == "table":
                state["depth"] += 1
            if state["depth"] > 1 or tag not in ("table", "thead", "tbody", "tfoot", "tr", "td", "th"):
                if cell is not None:
                    cell.append(self.get_starttag_text())
                return
            if tag == "thead":
                state["thead"] = True
            elif tag in ("tbody", "tfoot"):
                state["thead"] = False
            elif tag == "tr":
                close_cell()
                rows.append([])
            elif tag in ("td", "th"):
                close_cell()
                cell, state["header"] = [], tag == "th" or state["thead"]

        def handle_endtag(self, tag):
            if state["depth"] > 1 or tag not in ("table", "thead", "tbody", "tfoot", "tr", "td", "th"):
                if cell is not None and tag not in VOID:
                    cell.append(f"</{tag}>")
                if tag == "table":
                    state["depth"] -= 1
                return
            if tag in ("td", "th", "tr", "table"):
                close_cell()
            if tag == "thead":
                state["thead"] = False
            if tag == "table":
                state["depth"] -= 1

        def handle_data(self, data):
            if cell is not None:
                cell.append(escape(data, quote=False))

    parser = Rows(convert_charrefs=True)
    parser.feed(html)
    parser.close()
    close_cell()
    return [row for row in rows if row]


def _render_table(rows: list[list[tuple[bool, str]]]) -> str:
    """GFM table; the first row is the header when it is made of header cells, else the header row is empty
    (the frontend hides it). A one-column table is a box around a note: a quote."""
    width = max(len(row) for row in rows)
    if width == 1:
        paragraphs = [p for row in rows for _, text in row for p in text.split("\n\n") if p]
        return "\n>\n".join(f"> {p}" for p in paragraphs)

    def line(cells: list[str]) -> str:
        cells = cells + [""] * (width - len(cells))
        return "| " + " | ".join(c.replace("|", r"\|").replace("\n\n", CELL_BREAK) for c in cells) + " |"

    header = rows[0] if all(is_header for is_header, _ in rows[0]) else None
    body = rows[1:] if header else rows
    lines = [line([text for _, text in header] if header else []), "|" + " --- |" * width]
    return "\n".join(lines + [line([text for _, text in row]) for row in body])


def _finish(text: str, blocks: list[str] = ()) -> str:
    # emphasis can't span lines in Markdown: close it at each line end and reopen on the next line
    lines, state = [], {BOLD_ON: False, ITALIC_ON: False}
    for line in text.split("\n"):
        reopen = "".join(m for m, on in state.items() if on)
        for ch in line:
            if ch in (BOLD_ON, ITALIC_ON):
                state[ch] = True
            elif ch in (BOLD_OFF, ITALIC_OFF):
                state[chr(ord(ch) - 1)] = False
        close = "".join(chr(ord(m) + 1) for m, on in reversed(state.items()) if on)
        lines.append(reopen + line + close)
    text = "\n".join(lines)
    previous = None
    while previous != text:
        previous = text
        text = re.sub(f"([{BOLD_ON}{ITALIC_ON}])([ \t]+)", r"\2\1", text)  # "** word**" -> " **word**"
        text = re.sub(f"([ \t]+)([{BOLD_OFF}{ITALIC_OFF}])", r"\2\1", text)
        text = re.sub(f"[{BOLD_ON}-{ITALIC_OFF}]+", lambda m: _merge_marks(m[0]), text)
    text = text.translate({ord(BOLD_ON): "**", ord(BOLD_OFF): "**", ord(ITALIC_ON): "*", ord(ITALIC_OFF): "*"})
    paragraphs = []
    for line in text.split("\n"):
        if m := re.fullmatch(rf"[*\s]*{BLOCK}(\d+){BLOCK}[*\s]*", line):
            paragraphs.append(blocks[int(m[1])])  # a table, inside emphasis or not
        elif line := " ".join(line.split()):
            paragraphs.append(re.sub(r"^([>#])", r"\\\1", line))  # text, not a quote or a heading
    return "\n\n".join(paragraphs)


def _merge_marks(run: str) -> str:
    """Adjacent emphasis marks: a mark and its opposite cancel ("</i><b><i>" is just "<b>"); closing comes before
    opening, bold outside italic."""
    marks: list[str] = []
    for ch in run:
        opposite = chr(ord(ch) + 1) if ch in (BOLD_ON, ITALIC_ON) else chr(ord(ch) - 1)
        if opposite in marks:
            marks.remove(opposite)
        else:
            marks.append(ch)
    closing = sorted((m for m in marks if m in (BOLD_OFF, ITALIC_OFF)), key=lambda m: m != ITALIC_OFF)
    opening = sorted((m for m in marks if m in (BOLD_ON, ITALIC_ON)), key=lambda m: m != BOLD_ON)
    return "".join(closing + opening)


def html_to_markdown(html: str, image: Callable[[str], str | None] = lambda src: None, in_cell: bool = False) -> str:
    """`image(src)` returns the link target for an <img> (None: missing, a placeholder is written instead).
    `in_cell`: the HTML of a table cell (tables nested in it become plain lines)."""
    converter = _Converter(image, in_cell)
    converter.feed(html)
    converter.close()
    return converter.markdown()


def plain_text(html: str) -> str:
    return re.sub(r"[*\\]", "", html_to_markdown(html))
