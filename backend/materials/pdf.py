"""The PDF of a material: the one its teacher exports from her document and uploads with a version, checked on
upload, and the copy a student downloads, the same pages with a line at the foot of each saying whom it was licensed
to. pypdf (BSD), not PyMuPDF (AGPL)."""
import io

from django.utils.translation import gettext as _
from pypdf import PageObject, PdfReader, PdfWriter
from pypdf.generic import ContentStream, DictionaryObject, NameObject

MAX_PDF_BYTES = 50 * 1024 * 1024
MAX_PAGES = 2000

FONT_SIZE = 7.5
MARGIN = 36  # from the page's left edge, in points (half an inch)
BASELINE = 14  # from its bottom edge: below Word's footer (half an inch up), inside what printers print


class PdfError(Exception):
    """The PDF can't be used; the message says why, in the user's language."""


def check(data: bytes) -> int:
    """Refuse what isn't a readable PDF a student could be given; returns its number of pages."""
    if len(data) > MAX_PDF_BYTES:
        raise PdfError(_("The PDF is larger than %(mb)d MB.") % {"mb": MAX_PDF_BYTES // 2**20})
    if not data.startswith(b"%PDF-"):
        raise PdfError(_("Upload the PDF exported from the same document (.pdf)."))
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise PdfError(_("The PDF has a password: export it again without one."))
        pages = len(reader.pages)
    except PdfError:
        raise
    except Exception:  # noqa: BLE001: pypdf raises many kinds of errors on a broken file
        raise PdfError(_("This PDF can't be read: export it again from Word.")) from None
    if not 1 <= pages <= MAX_PAGES:
        raise PdfError(_("The PDF must have between 1 and %(max)d pages.") % {"max": MAX_PAGES})
    return pages


def _pdf_string(text: str) -> bytes:
    """`text` as a PDF string in WinAnsiEncoding (Portuguese accents included); what it can't hold becomes "?"."""
    raw = text.encode("cp1252", errors="replace")
    return b"(" + raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)") + b")"


def _width(text: str) -> float:
    """About how wide `text` is in Helvetica, in ems (its widths, by kind of character): enough for the box behind
    it."""
    narrow, wide = set(" .,:;'!|il·ìíîïÌÍÎÏ-ftrj()[]/"), set("mwMW@%")
    return sum(0.3 if c in narrow else 0.9 if c in wide else 0.68 if c.isupper() else 0.56 for c in text)


def _overlay(page: PageObject, line: str) -> PageObject:
    box = page.cropbox
    overlay = PageObject.create_blank_page(width=box.width, height=box.height)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica"),
                             NameObject("/Encoding"): NameObject("/WinAnsiEncoding")})
    overlay[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/StdyStamp"): font})})
    x, y = float(box.left) + MARGIN, float(box.bottom) + BASELINE
    width = _width(line) * FONT_SIZE
    # a white box behind the line, so it reads on a picture too (a cover's photo)
    content = (b"q 1 g %.2f %.2f %.2f %.2f re f Q " % (x - 3, y - 3, width + 6, FONT_SIZE + 4)
               + b"q 0.4 g BT /StdyStamp %.1f Tf %.2f %.2f Td " % (FONT_SIZE, x, y)
               + _pdf_string(line) + b" Tj ET Q")
    stream = ContentStream(None, None)
    stream.set_data(content)
    overlay.replace_contents(stream)
    return overlay


def stamp(data: bytes, line: str) -> bytes:
    """The PDF with `line` at the foot of every page, on top of what's there."""
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(data)))
    for page in writer.pages:
        page.transfer_rotation_to_content()  # a landscape page turned by /Rotate: the line still goes at its foot
        page.merge_page(_overlay(page, line))
        page.compress_content_streams()  # merging leaves them uncompressed: twice the size otherwise
    writer.add_metadata({"/Subject": line})
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()
