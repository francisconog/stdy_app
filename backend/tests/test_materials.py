"""Materials: the .docx converter (on a document built here, and on a real one when it is on this machine), who
lists and reads what, reading positions, the teacher's uploads and versions, the images' gate, and the PDF: checked
on upload, downloaded by readers with their name on every page."""
import io
import zipfile
from datetime import timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone, translation

from audit.models import Event, Kind
from brands.models import Brand
from content.models import AccessGrant, License
from materials.convert import ConvertError, convert
from materials.models import Material, MaterialVersion, ReadingPosition
from materials.pdf import PdfError, check, stamp
from materials.services import upload_material
from tests.local_data import needs_data
from tests.test_access import client_for, world  # noqa: F401 (fixture)

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def english():
    """The messages are checked in English: a request in an earlier test may have left Portuguese active."""
    with translation.override("en"):
        yield


def _png() -> bytes:
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (2, 2), "red").save(out, "PNG")
    return out.getvalue()


PNG = _png()
SAMPLE = "materials/samples/PE18_Revisao_Geral_Parte_Especial_Amanda_Palacio.docx"

NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"')
STYLES = (f'<w:styles {NS}>'
          '<w:style w:styleId="Ttulo1"><w:name w:val="heading 1"/></w:style>'
          '<w:style w:styleId="Ttulo2"><w:name w:val="heading 2"/></w:style>'
          '<w:style w:styleId="Sumrio1"><w:name w:val="toc 1"/></w:style></w:styles>')
NUMBERING = (f'<w:numbering {NS}><w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:numFmt w:val="decimal"/>'
             '</w:lvl></w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>')
RELS = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="image" Target="media/image1.png"/>'
        '<Relationship Id="rId2" Type="image" Target="media/image2.emf"/>'
        '<Relationship Id="rId3" Type="hyperlink" Target="https://www.planalto.gov.br/" TargetMode="External"/>'
        '</Relationships>')


def p(text: str = "", style: str = "", runs: str = "", num: str = "") -> str:
    props = (f'<w:pStyle w:val="{style}"/>' if style else "") + (
        f'<w:numPr><w:ilvl w:val="0"/><w:numId w:val="{num}"/></w:numPr>' if num else "")
    return f'<w:p><w:pPr>{props}</w:pPr>{runs or run(text)}</w:p>'


def run(text: str, props: str = "") -> str:
    return f'<w:r><w:rPr>{props}</w:rPr><w:t xml:space="preserve">{text}</w:t></w:r>'


def image(rid: str) -> str:
    return f'<w:r><w:drawing><wp:inline><a:graphic><a:graphicData><a:blip r:embed="{rid}"/></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>'


def cell(text: str, fill: str = "") -> str:
    shading = f'<w:tcPr><w:shd w:fill="{fill}"/></w:tcPr>' if fill else ""
    return f"<w:tc>{shading}{p(text)}</w:tc>"


def docx(body: str, extra: dict | None = None, prolog: str = "") -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", f"{prolog}<w:document {NS}><w:body>{body}</w:body></w:document>")
        z.writestr("word/styles.xml", STYLES)
        z.writestr("word/numbering.xml", NUMBERING)
        z.writestr("word/_rels/document.xml.rels", RELS)
        z.writestr("word/media/image1.png", PNG)
        z.writestr("word/media/image2.emf", b"not shown in browsers")
        for name, data in (extra or {}).items():
            z.writestr(name, data)
    return out.getvalue()


TOC = ('<w:sdt><w:sdtPr><w:docPartObj><w:docPartGallery w:val="Table of Contents"/></w:docPartObj></w:sdtPr>'
       f'<w:sdtContent>{p("1. Crimes contra a vida .... 3", "Sumrio1")}</w:sdtContent></w:sdt>')
DOCUMENT = (
    p("Revisão geral") + p(runs=image("rId1")) + TOC
    + p("Como usar", "Ttulo1") + p(runs=run("Leia ") + run("tudo", "<w:b/>") + run(".")) + p("Primeiro", num="1")
    + p("Segundo", num="1")
    + p("1. Crimes contra a vida", "Ttulo1") + p(runs=image("rId1")) + p("1.1. Números que caem", "Ttulo2")
    + "<w:tbl><w:tr>" + cell("Número", "8C1B28") + cell("Onde", "8C1B28") + "</w:tr><w:tr>"
    + f'<w:tc>{p(runs=run("1/3", "<w:b/><w:color w:val=\"8C1B28\"/>"))}</w:tc>' + cell("Art. 121") + "</w:tr></w:tbl>"
    + p(runs='<w:hyperlink r:id="rId3">' + run("Planalto") + "</w:hyperlink>" + image("rId2"))
)


# --- the converter -----------------------------------------------------------------------------------------
def test_chapters_come_from_heading_1():
    c = convert(docx(DOCUMENT))
    assert [(ch.key, ch.title) for ch in c.chapters] == [("como-usar", "Como usar"),
                                                         ("1-crimes-contra-a-vida", "1. Crimes contra a vida")]
    first, second = c.chapters
    assert first.body == "Leia **tudo**.\n\n1. Primeiro\n\n2. Segundo"
    assert second.headings == ["1.1. Números que caem"]
    assert second.body.split("\n\n") == [
        "![](img/image1.png)", "## 1.1. Números que caem",
        "| Número | Onde |\n| --- | --- |\n| <span class=\"c-red\">**1/3**</span> | Art. 121 |",  # her red: the palette's
        "[Planalto](https://www.planalto.gov.br/)"]
    assert set(c.images) == {"image1.png"}
    assert c.warnings == ["2 paragraphs or tables before the first chapter (the cover) were left out.",
                          "1 images in a format browsers don't show were left out: use PNG or JPEG."]
    assert c.words == sum(ch.words for ch in c.chapters) and first.words == 6  # heading, text and list


@pytest.mark.parametrize("data, message", [
    (b"not a zip", "This is not a Word document"),
    (docx(p("Sem capítulos")), "No chapters found"),
    (docx("", prolog="<!DOCTYPE x [<!ENTITY a 'b'>]>"), "This is not a Word document"),
])
def test_what_is_refused(data, message):
    with pytest.raises(ConvertError, match=message):
        convert(data)


def test_a_bomb_is_refused_before_reading():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", "<a/>" + " " * 5_000_000)
    with pytest.raises(ConvertError, match="suspiciously compressed"):
        convert(out.getvalue())


@needs_data(SAMPLE)
def test_a_real_material():
    from ingest.paths import DEFAULT_DATA_DIR

    c = convert((DEFAULT_DATA_DIR / SAMPLE).read_bytes())
    assert len(c.chapters) == 19 and c.chapters[0].title == "COMO USAR ESTE MATERIAL"
    assert len(c.images) == 17 and c.words > 20_000
    assert all(ch.body for ch in c.chapters) and '<span class="c-red">' in c.chapters[1].body


# --- who lists and reads what ------------------------------------------------------------------------------
def upload(file: bytes = None, name="Revisão.docx", **kw) -> SimpleUploadedFile:
    return SimpleUploadedFile(name, file or docx(DOCUMENT), **kw)


@pytest.fixture
def material(world):
    users, _, _ = world
    m = upload_material(upload(), owner=users["ana"], title="Revisão geral").material
    m.status = Material.Status.PUBLISHED
    m.save()
    return m


def listed(user) -> dict[str, bool]:
    return {m["title"]: m["locked"] for m in client_for(user).get("/api/materials").json()}


def test_listing_and_reading_follow_the_catalog_level(world, material):
    users, decks, _ = world
    stu, ana = users["stu"], users["ana"]
    url = f"/api/materials/{material.pk}"
    assert listed(stu) == {} and client_for(stu).get(url).status_code == 404  # no catalog: nothing
    AccessGrant.objects.create(user=stu, edition=decks["ana"])  # a deck's grant opens no materials
    assert listed(stu) == {}
    grant = AccessGrant.objects.create(user=stu, teacher=ana, level=AccessGrant.Level.FLASHCARDS)
    assert listed(stu) == {"Revisão geral": True}
    locked = client_for(stu).get(url)
    assert locked.status_code == 403 and "Ask your teacher" in locked.json()["detail"]
    assert client_for(stu).get(f"{url}/chapters/como-usar").status_code == 403
    AccessGrant.objects.create(user=stu, teacher=ana, level=AccessGrant.Level.MATERIALS)
    assert listed(stu) == {"Revisão geral": False}
    detail = client_for(stu).get(url).json()
    assert [c["key"] for c in detail["chapters"]] == ["como-usar", "1-crimes-contra-a-vida"]
    assert detail["preview"] is False and detail["version"] == 1 and detail["position"] is None

    AccessGrant.objects.filter(user=stu).update(expires_at=timezone.now() - timedelta(days=1))
    assert listed(stu) == {}  # expired
    AccessGrant.objects.filter(pk=grant.pk).update(expires_at=None)
    Material.objects.filter(pk=material.pk).update(license=License.PRIVATE)
    assert listed(stu) == {}  # a grant never opens private content
    Material.objects.filter(pk=material.pk).update(license=License.SELLABLE, status="draft", published_at=None)
    assert listed(stu) == {}  # a draft: its owner only
    assert listed(ana) == {"Revisão geral": False} and listed(users["admin"]) == {"Revisão geral": False}
    assert listed(users["bia"]) == {} and client_for(users["bia"]).get(url).status_code == 404


def test_only_admins_have_the_material_admin(world, material):
    """The license, which decides whether students may read it, is set by admins; nothing is added or deleted
    there."""
    users, _, _ = world
    url = f"/admin/materials/material/{material.pk}/change/"
    assert client_for(users["ana"]).get(url).status_code == 403  # staff, without Material permissions
    admin = client_for(users["admin"])
    assert admin.get(url).status_code == 200
    assert admin.get("/admin/materials/material/add/").status_code == 403
    assert admin.get(f"/admin/materials/material/{material.pk}/delete/").status_code == 403


def test_anonymous_gets_401(world, material):
    from django.test import Client

    assert Client().get("/api/materials").status_code == 401
    assert Client().get(f"/api/materials/{material.pk}").status_code == 401


def test_a_brand_host_lists_its_teachers_materials(world, material, settings):
    users, _, _ = world
    AccessGrant.objects.create(user=users["stu"], teacher=users["ana"], level=AccessGrant.Level.MATERIALS)
    Brand.objects.create(host="amanda.localhost", name="Amanda").owners.add(users["ana"])
    Brand.objects.create(host="outra.localhost", name="Outra").owners.add(users["bia"])
    c = client_for(users["stu"])
    assert [m["title"] for m in c.get("/api/materials", HTTP_HOST="amanda.localhost").json()] == ["Revisão geral"]
    assert c.get("/api/materials", HTTP_HOST="outra.localhost").json() == []


def test_reading_a_chapter_and_keeping_the_position(world, material):
    users, _, _ = world
    stu = users["stu"]
    AccessGrant.objects.create(user=stu, teacher=users["ana"], level=AccessGrant.Level.MATERIALS)
    c = client_for(stu)
    url = f"/api/materials/{material.pk}"
    ch = c.get(f"{url}/chapters/1-crimes-contra-a-vida").json()
    assert ch["previous"] == {"key": "como-usar", "title": "Como usar"} and ch["next"] is None
    image_url = ch["body"].split("](")[1].split(")")[0]
    assert image_url.startswith(f"/media/materials/{material.pk}/") and "?v=" in image_url
    assert c.get(image_url).status_code == 200  # the image, for a reader
    assert client_for(users["bia"]).get(image_url).status_code == 404  # not for anyone else
    AccessGrant.objects.create(user=users["bia"], teacher=users["ana"], level=AccessGrant.Level.FLASHCARDS)
    assert client_for(users["bia"]).get(image_url).status_code == 404  # nor at level 1 (the title, locked)
    assert c.get(f"{url}/chapters/nada").status_code == 404

    assert c.put(f"{url}/position", {"chapter": "1-crimes-contra-a-vida", "fraction": 0.5},
                 content_type="application/json").status_code == 204
    assert c.put(f"{url}/position", {"chapter": "nada", "fraction": 0.5},
                 content_type="application/json").status_code == 422
    assert c.put(f"{url}/position", {"chapter": "como-usar", "fraction": 2},
                 content_type="application/json").status_code == 422
    [m] = c.get("/api/materials").json()
    assert m["position"] == {"chapter": "1-crimes-contra-a-vida", "fraction": 0.5} and m["progress"] == 0.75
    assert c.get(url).json()["progress"] == 0.75
    assert c.get(f"{url}?version={material.current_id}").status_code == 404  # previews: owner and admins only


# --- the teacher's area ------------------------------------------------------------------------------------
def test_teachers_upload_and_manage_their_own(world):
    users, _, _ = world
    ana, bia, stu = (client_for(users[u]) for u in ("ana", "bia", "stu"))
    assert stu.get("/api/teaching/materials").status_code == 403
    assert stu.post("/api/teaching/materials", {"file": upload(), "rights": True}).status_code == 403
    assert ana.post("/api/teaching/materials", {"file": upload()}).status_code == 422  # rights not declared
    bad = ana.post("/api/teaching/materials", {"file": upload(b"x", name="a.pdf"), "rights": True})
    assert bad.status_code == 422 and "Word document" in bad.json()["detail"]
    r = ana.post("/api/teaching/materials", {"file": upload(), "rights": True})
    assert r.status_code == 201, r.content
    body = r.json()
    assert (body["chapters"], body["material"]["status"], body["material"]["version"]) == (2, "draft", 1)
    assert body["material"]["title"] == "Revisão" and len(body["warnings"]) == 2
    mid = body["material"]["id"]
    assert Event.objects.filter(kind=Kind.MATERIAL_UPLOADED).exists()
    assert Event.objects.filter(kind=Kind.UPLOAD_REJECTED).count() == 1

    assert [m["id"] for m in ana.get("/api/teaching/materials").json()] == [mid]
    assert bia.get("/api/teaching/materials").json() == []
    assert bia.patch(f"/api/teaching/materials/{mid}", {"title": "x"}, content_type="application/json").status_code == 404
    assert bia.get(f"/api/teaching/materials/{mid}/versions").status_code == 404
    r = ana.patch(f"/api/teaching/materials/{mid}", {"title": "Revisão geral", "status": "published"},
                  content_type="application/json")
    assert r.json()["status"] == "published" and Material.objects.get(pk=mid).published_at is not None
    assert ana.patch(f"/api/teaching/materials/{mid}", {"status": "draft"},
                     content_type="application/json").status_code == 422  # publishing can't be undone
    assert [m["owner"] for m in client_for(users["admin"]).get("/api/teaching/materials").json()] == ["ana"]


def test_a_new_version_is_previewed_then_applied(world, material):
    users, _, _ = world
    stu = users["stu"]
    AccessGrant.objects.create(user=stu, teacher=users["ana"], level=AccessGrant.Level.MATERIALS)
    ReadingPosition.objects.create(user=stu, material=material, chapter="1-crimes-contra-a-vida", fraction=0.4)
    ana = client_for(users["ana"])
    url = f"/api/teaching/materials/{material.pk}/versions"
    changed = DOCUMENT.replace("Leia ", "Leia com calma ").replace("1. Crimes contra a vida", "2. Furto") + (
        p("Anexo", "Ttulo1") + p("Mais."))
    r = ana.post(url, {"file": upload(docx(changed)), "rights": True})
    assert r.status_code == 201, r.content
    v = r.json()
    assert v["status"] == "pending" and v["number"] is None
    assert v["counts"] == {"unchanged": 0, "changed": 1, "new": 2, "removed": 1}
    assert v["changed"] == {"changed": ["Como usar"], "new": ["2. Furto", "Anexo"], "removed": ["1. Crimes contra a vida"]}

    # students still read version 1; its owner reads the preview, and her reading isn't kept
    assert len(client_for(stu).get(f"/api/materials/{material.pk}").json()["chapters"]) == 2
    preview = ana.get(f"/api/materials/{material.pk}?version={v['id']}").json()
    assert preview["preview"] is True and len(preview["chapters"]) == 3
    assert ana.get(f"/api/materials/{material.pk}/chapters/anexo?version={v['id']}").json()["body"] == "Mais."
    assert client_for(users["bia"]).post(f"{url}/{v['id']}/apply").status_code == 404

    r = ana.post(f"{url}/{v['id']}/apply")
    assert r.status_code == 200 and r.json()["number"] == 2
    assert ana.post(f"{url}/{v['id']}/apply").status_code == 422  # already applied
    assert ana.delete(f"{url}/{v['id']}").status_code == 422  # applied versions stay
    [m] = client_for(stu).get("/api/materials").json()
    assert m["chapters"] == 3 and m["progress"] == round(0.4 / 3, 4)  # its chapter is gone: back to the first

    # a preview made before another version was applied can't be applied; a dropped one goes with its files
    old = ana.post(url, {"file": upload(), "rights": True}).json()
    newer = ana.post(url, {"file": upload(docx(changed)), "rights": True}).json()
    assert not MaterialVersion.objects.filter(pk=old["id"]).exists()  # replaced by the newer preview
    doc = ana.get(f"{url}/{newer['id']}/document")
    assert doc.status_code == 200 and doc["Content-Disposition"].startswith("attachment")
    MaterialVersion.objects.filter(pk=newer["id"]).update(based_on=1)
    assert "Another version" in ana.post(f"{url}/{newer['id']}/apply").json()["detail"]
    assert ana.delete(f"{url}/{newer['id']}").status_code == 204
    assert [x["number"] for x in ana.get(url).json()] == [2, 1]


# --- the PDF -----------------------------------------------------------------------------------------------
def make_pdf(pages: int = 2, rotate: int = 0, password: str = "") -> bytes:
    from pypdf import PdfWriter

    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=595, height=842)  # A4
    if rotate:
        writer.pages[-1].rotate(rotate)
    if password:
        writer.encrypt(password)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def pdf_upload(data: bytes = None, name="Revisão.pdf") -> SimpleUploadedFile:
    return SimpleUploadedFile(name, data or make_pdf(), content_type="application/pdf")


def texts(data: bytes) -> list[str]:
    from pypdf import PdfReader

    return [page.extract_text() for page in PdfReader(io.BytesIO(data)).pages]


@pytest.mark.parametrize("data, message", [
    (b"PK\x03\x04 a docx", "Upload the PDF"),
    (b"%PDF-1.7 not really", "can't be read"),
    (make_pdf(password="x"), "has a password"),
])
def test_what_pdf_is_refused(data, message):
    with pytest.raises(PdfError, match=message):
        check(data)


def test_every_page_says_whom_it_was_licensed_to():
    line = "Licenciado para João Ação · joao@exemplo.com"  # accents fit the standard font's encoding
    data = make_pdf(pages=3, rotate=90)  # a page turned by /Rotate: the line still goes at its foot
    assert check(data) == 3
    out = stamp(data, line)
    assert [t.strip() for t in texts(out)] == [line] * 3
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(out))
    assert reader.metadata["/Subject"] == line and reader.pages[2].rotation == 0


def test_students_download_the_pdf_with_their_name(world, material, settings):
    from accounts.models import Profile

    users, _, _ = world
    stu, ana = users["stu"], users["ana"]
    teacher = client_for(ana)
    url = f"/api/materials/{material.pk}/pdf"
    versions = f"/api/teaching/materials/{material.pk}/versions/{material.current_id}"
    AccessGrant.objects.create(user=stu, teacher=ana, level=AccessGrant.Level.MATERIALS)
    c = client_for(stu)
    none = c.get(url)
    assert none.status_code == 404 and "no PDF yet" in none.json()["detail"]
    assert c.get("/api/materials").json()[0]["pdf"] is False

    # the teacher adds it to the current version (another teacher can't; a .docx isn't a PDF)
    assert teacher.post(f"{versions}/pdf", {"file": pdf_upload()}).status_code == 422  # rights not declared
    bad = teacher.post(f"{versions}/pdf", {"file": upload(), "rights": True})
    assert bad.status_code == 422 and "PDF" in bad.json()["detail"]
    assert client_for(users["bia"]).post(f"{versions}/pdf", {"file": pdf_upload(), "rights": True}).status_code == 404
    r = teacher.post(f"{versions}/pdf", {"file": pdf_upload(), "rights": True})
    assert r.status_code == 200 and (r.json()["has_pdf"], r.json()["pdf_pages"]) == (True, 2)
    assert Event.objects.filter(kind=Kind.MATERIAL_PDF_UPLOADED).count() == 1
    first = MaterialVersion.objects.get(pk=material.current_id).pdf

    assert c.get("/api/materials").json()[0]["pdf"] is True and c.get(f"/api/materials/{material.pk}").json()["pdf"]
    got = c.get(url)
    assert got.status_code == 200 and got["Content-Type"] == "application/pdf"
    assert got["Content-Disposition"].startswith("attachment") and "no-store" in got["Cache-Control"]
    body = b"".join(got.streaming_content)
    assert [t.strip() for t in texts(body)] == ["Licensed to stu · stu@example.com"] * 2
    event = Event.objects.get(kind=Kind.MATERIAL_DOWNLOADED)
    assert (event.user_id, event.detail["material"]) == (stu.pk, material.pk)
    Profile.objects.update_or_create(user=stu, defaults={"full_name": "Estudante da Silva"})
    assert "Licensed to Estudante da Silva · stu@example.com" in texts(b"".join(c.get(url).streaming_content))[0]

    # level 1: locked; no catalog: not there; the teacher's own copy carries no name
    AccessGrant.objects.create(user=users["bia"], teacher=ana, level=AccessGrant.Level.FLASHCARDS)
    assert client_for(users["bia"]).get(url).status_code == 403
    AccessGrant.objects.filter(user=stu).update(revoked_at=timezone.now())
    assert c.get(url).status_code == 404
    original = teacher.get(f"{versions}/pdf")
    assert original.status_code == 200 and texts(b"".join(original.streaming_content)) == ["", ""]

    # replacing it drops the old file
    assert teacher.post(f"{versions}/pdf", {"file": pdf_upload(make_pdf(4)), "rights": True}).json()["pdf_pages"] == 4
    assert not (settings.INGEST_DATA_DIR / first).exists()


def test_the_pdf_can_come_with_the_document(world, material, settings):
    users, _, _ = world
    ana = client_for(users["ana"])
    uploads = settings.INGEST_DATA_DIR / "materials" / "uploads"
    kept = set(uploads.iterdir())
    bad = ana.post("/api/teaching/materials", {"file": upload(), "pdf": pdf_upload(b"%PDF-1.7 no"), "rights": True})
    assert bad.status_code == 422 and "can't be read" in bad.json()["detail"]
    assert set(uploads.iterdir()) == kept and Material.objects.count() == 1  # nothing kept, the .docx included

    r = ana.post("/api/teaching/materials", {"file": upload(), "pdf": pdf_upload(), "rights": True})
    assert r.status_code == 201 and r.json()["material"]["has_pdf"] is True

    url = f"/api/teaching/materials/{material.pk}/versions"
    v = ana.post(url, {"file": upload(), "pdf": pdf_upload(make_pdf(3)), "rights": True}).json()
    assert (v["has_pdf"], v["pdf_pages"]) == (True, 3)
    pdf_file = settings.INGEST_DATA_DIR / MaterialVersion.objects.get(pk=v["id"]).pdf
    owner_preview = ana.get(f"/api/materials/{material.pk}/pdf?version={v['id']}")
    assert owner_preview.status_code == 200  # its owner checks the preview's PDF
    assert ana.delete(f"{url}/{v['id']}").status_code == 204 and not pdf_file.exists()  # dropped with its files
