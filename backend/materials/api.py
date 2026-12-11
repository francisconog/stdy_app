"""Materials (subscription level 2): students read them chapter by chapter, and the app keeps where they stopped;
teachers upload them in the teacher's area, as a .docx, and preview each new version before applying it.

Reading: `/materials` lists what the user may see, locked below level 2 (the titles only); a material and its
chapters are reached through `Material.objects.readable_by` (404 when not listed, 403 when locked). Its owner and
admins can also read a preview (`version`), and their reading isn't kept.
A material's PDF (`/materials/{id}/pdf`), when its teacher uploaded one, is downloaded through the same gate, with
the reader's name and e-mail at the foot of every page; each download is a security event.
Teaching: `/teaching/materials…`, owners see only their own (anything else is a 404); admins see every one.
"""
import io
import re
from datetime import datetime
from typing import Literal

from django.db.models import Count
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from ninja import Field as SchemaField
from ninja import File, Form, Router, Schema, Status, UploadedFile

from audit.events import record
from audit.models import Kind
from brands.hosts import brand_id
from content.models import License
from materials.models import Chapter, Material, MaterialVersion, ReadingPosition
from materials.services import (UploadError, apply_version, attach_pdf, cancel_version, document_path,
                                licensed_copy, pdf_path, preview_version, upload_material)
from teaching.api import is_teacher

router = Router(tags=["materials"])


class Error(Schema):
    detail: str


IMAGE = re.compile(r"\]\(img/([\w.-]+)\)")


# --- reading -----------------------------------------------------------------------------------------------
class MaterialPosition(Schema):
    chapter: str = SchemaField(description="The chapter's key")
    fraction: float = SchemaField(ge=0, le=1, description="How far into the chapter, 0–1")


class MaterialOut(Schema):
    id: int
    title: str
    teacher: str
    chapters: int
    words: int
    locked: bool = SchemaField(description="Listed, but the student's level doesn't include materials: the title "
                                           "only")
    draft: bool = SchemaField(description="Not published: only its owner and admins see it")
    position: MaterialPosition | None = SchemaField(description="Where the user stopped; null: not started")
    progress: float | None = SchemaField(description="0–1: the chapters before the position, plus the part read")
    read_at: datetime | None = SchemaField(description="When the position was last saved")
    pdf: bool = SchemaField(description="Its current version has a PDF to download")
    updated_at: datetime | None = SchemaField(description="When its current version was applied")


def _progress(keys: list[str], position: ReadingPosition | None) -> float | None:
    if position is None or not keys:
        return None
    index = keys.index(position.chapter) if position.chapter in keys else 0
    return round((index + position.fraction) / len(keys), 4)


def material_out(m: Material, readable: set[int], positions: dict[int, ReadingPosition],
                 keys: dict[int, list[str]]) -> dict:
    position = positions.get(m.pk)
    chapter_keys = keys.get(m.current_id or 0, [])
    return {"id": m.pk, "title": m.title, "teacher": m.owner.display_name, "chapters": len(chapter_keys),
            "words": m.current.words if m.current else 0, "locked": m.pk not in readable,
            "draft": m.status != Material.Status.PUBLISHED,
            "position": {"chapter": position.chapter, "fraction": position.fraction} if position else None,
            "progress": _progress(chapter_keys, position), "read_at": position.updated_at if position else None,
            "pdf": bool(m.current and m.current.pdf), "updated_at": m.current.applied_at if m.current else None}


def _keys(version_ids) -> dict[int, list[str]]:
    keys: dict[int, list[str]] = {}
    for vid, key in Chapter.objects.filter(version__in=version_ids).values_list("version_id", "key"):
        keys.setdefault(vid, []).append(key)
    return keys


@router.get("/materials", response=list[MaterialOut])
def materials(request):
    """The materials of the teachers whose catalog the user has (and their own), on this host; below level 2
    they are listed locked. Most recently read first, then by title."""
    listed = list(Material.objects.listed_to(request.user).in_brand(brand_id(request)).filter(current__isnull=False)
                  .select_related("owner", "current").distinct())
    readable = set(Material.objects.readable_by(request.user).filter(pk__in=[m.pk for m in listed])
                   .values_list("pk", flat=True))
    positions = {p.material_id: p for p in ReadingPosition.objects.filter(user=request.user, material__in=readable)}
    keys = _keys([m.current_id for m in listed])
    out = [material_out(m, readable, positions, keys) for m in listed]
    return sorted(out, key=lambda m: (m["read_at"] is None, -(m["read_at"].timestamp() if m["read_at"] else 0),
                                      m["locked"], m["title"].lower()))


def _readable(request, material_id: int, version_id: int | None) -> tuple[Material, MaterialVersion, bool]:
    """The material and the version to read; 404 when not listed, 403 (UploadError) when locked. A preview
    (`version_id`) is for its owner and admins only."""
    material = get_object_or_404(Material.objects.listed_to(request.user).select_related("owner", "current"),
                                 pk=material_id)
    if not Material.objects.readable_by(request.user).filter(pk=material.pk).exists():
        raise PermissionError
    if version_id is not None:
        if not (request.user.is_superuser or material.owner_id == request.user.pk):
            raise MaterialVersion.DoesNotExist
        return material, get_object_or_404(material.versions, pk=version_id), True
    if material.current is None:
        raise MaterialVersion.DoesNotExist
    return material, material.current, False


def _locked():
    return Status(403, {"detail": _("Ask your teacher for access to their materials.")})


class MaterialChapterItem(Schema):
    key: str
    title: str
    words: int
    headings: list[str] = SchemaField(description="Its sections (the document's Heading 2)")


class MaterialDetailOut(Schema):
    id: int
    title: str
    teacher: str
    preview: bool = SchemaField(description="A version not applied yet, read by its owner: the position isn't kept")
    version: int | None = SchemaField(description="Its number; null for a preview")
    pdf: bool = SchemaField(description="This version has a PDF to download")
    chapters: list[MaterialChapterItem]
    position: MaterialPosition | None
    progress: float | None


@router.get("/materials/{material_id}", response={200: MaterialDetailOut, 403: Error, 404: Error})
def material(request, material_id: int, version: int | None = None):
    try:
        m, v, preview = _readable(request, material_id, version)
    except PermissionError:
        return _locked()
    except MaterialVersion.DoesNotExist:
        return Status(404, {"detail": _("Not found.")})
    chapters = list(v.chapters.all())
    position = None if preview else ReadingPosition.objects.filter(user=request.user, material=m).first()
    return Status(200, {
        "id": m.pk, "title": m.title, "teacher": m.owner.display_name, "preview": preview,
        "version": v.number, "pdf": bool(v.pdf), "position": {"chapter": position.chapter, "fraction": position.fraction} if position else None,
        "progress": _progress([c.key for c in chapters], position),
        "chapters": [{"key": c.key, "title": c.title, "words": c.words, "headings": c.headings} for c in chapters]})


class MaterialChapterLink(Schema):
    key: str
    title: str


class MaterialChapterOut(Schema):
    key: str
    title: str
    body: str = SchemaField(description="Markdown, with the images' URLs")
    position: int = SchemaField(description="1, 2, …")
    previous: MaterialChapterLink | None
    next: MaterialChapterLink | None


@router.get("/materials/{material_id}/chapters/{key}", response={200: MaterialChapterOut, 403: Error, 404: Error})
def chapter(request, material_id: int, key: str, version: int | None = None):
    try:
        _m, v, _preview = _readable(request, material_id, version)
    except PermissionError:
        return _locked()
    except MaterialVersion.DoesNotExist:
        return Status(404, {"detail": _("Not found.")})
    chapters = list(v.chapters.only("key", "title", "position"))
    index = next((i for i, c in enumerate(chapters) if c.key == key), None)
    if index is None:
        return Status(404, {"detail": _("This chapter isn't in the material any more.")})
    c = Chapter.objects.get(pk=chapters[index].pk)
    urls = {i.name: i.url for i in v.images.all()}
    body = IMAGE.sub(lambda m: f"]({urls[m[1]]})" if m[1] in urls else "]()", c.body)
    link = lambda x: {"key": x.key, "title": x.title}  # noqa: E731
    return Status(200, {"key": c.key, "title": c.title, "body": body, "position": c.position,
                        "previous": link(chapters[index - 1]) if index > 0 else None,
                        "next": link(chapters[index + 1]) if index + 1 < len(chapters) else None})


@router.put("/materials/{material_id}/position", response={204: None, 403: Error, 404: Error, 422: Error})
def save_position(request, material_id: int, data: MaterialPosition):
    """Where the student stopped: a chapter of the current version and how far into it."""
    try:
        m, v, _preview = _readable(request, material_id, None)
    except PermissionError:
        return _locked()
    except MaterialVersion.DoesNotExist:
        return Status(404, {"detail": _("Not found.")})
    if not v.chapters.filter(key=data.chapter).exists():
        return Status(422, {"detail": _("This chapter isn't in the material any more.")})
    ReadingPosition.objects.update_or_create(user=request.user, material=m,
                                             defaults={"chapter": data.chapter, "fraction": data.fraction})
    return Status(204, None)


def _filename(title: str, extension: str, number: int | None = None) -> str:
    return f"{title}-v{number}.{extension}" if number else f"{title}.{extension}"


@router.get("/materials/{material_id}/pdf", response={403: Error, 404: Error})
def material_pdf(request, material_id: int, version: int | None = None):
    """The material's PDF, with the reader's name and e-mail at the foot of every page (who downloaded it is
    kept). `version`: a preview's, for its owner and admins."""
    try:
        m, v, _preview = _readable(request, material_id, version)
    except PermissionError:
        return _locked()
    except MaterialVersion.DoesNotExist:
        return Status(404, {"detail": _("Not found.")})
    data = licensed_copy(v, request.user)
    if data is None:
        return Status(404, {"detail": _("This material has no PDF yet.")})
    record(Kind.MATERIAL_DOWNLOADED, request, material=m.pk, name=m.title, version=v.pk, pages=v.pdf_pages)
    response = FileResponse(io.BytesIO(data), as_attachment=True, filename=_filename(m.title, "pdf"),
                            content_type="application/pdf")
    response["Cache-Control"] = "private, no-store"  # it carries the reader's name and e-mail
    return response


# --- the teacher's area -------------------------------------------------------------------------------------
def my_materials(user):
    return Material.objects.all() if user.is_superuser else Material.objects.filter(owner=user)


def _material(request, material_id: int) -> Material:
    return get_object_or_404(my_materials(request.user).select_related("owner", "current"), pk=material_id)


class TeachingMaterialOut(Schema):
    id: int
    title: str
    status: Literal["draft", "published"] = SchemaField(description="draft: only you see it; published: your "
                                                                    "students at level 2 or above read it")
    students_can_see: bool = SchemaField(description="Its license lets students read it (else only the owner and "
                                                     "admins do)")
    chapters: int
    words: int
    version: int | None = SchemaField(description="The current version's number")
    readers: int = SchemaField(description="Students who opened it (a reading position kept), the owner excluded")
    has_preview: bool = SchemaField(description="A new version waits to be applied")
    has_pdf: bool = SchemaField(description="Its current version has a PDF: students can download it")
    owner: str | None = SchemaField(description="The owner's name: admins see everyone's materials")
    updated_at: datetime | None


def teaching_material_out(m: Material, admin: bool) -> dict:
    return {"id": m.pk, "title": m.title, "status": m.status, "students_can_see": m.license in License.shareable(),
            "chapters": m.current.chapters.count() if m.current else 0, "words": m.current.words if m.current else 0,
            "version": m.current.number if m.current else None,
            "readers": m.positions.exclude(user=m.owner_id).count(),
            "has_preview": m.versions.filter(status=MaterialVersion.Status.PENDING).exists(),
            "has_pdf": bool(m.current and m.current.pdf),
            "owner": m.owner.display_name if admin else None,
            "updated_at": m.current.applied_at if m.current else None}


@router.get("/teaching/materials", response={200: list[TeachingMaterialOut], 403: Error})
def teaching_materials(request):
    if not is_teacher(request.user):
        return Status(403, {"detail": _("Only teachers have materials to manage.")})
    admin = request.user.is_superuser
    return Status(200, [teaching_material_out(m, admin)
                        for m in my_materials(request.user).select_related("owner", "current")])


class TeachingMaterialUploadOut(Schema):
    material: TeachingMaterialOut
    chapters: int
    warnings: list[str] = SchemaField(description="What was left out of the document (at most 20)")


@router.post("/teaching/materials", response={201: TeachingMaterialUploadOut, 403: Error, 422: Error})
def upload(request, file: File[UploadedFile], title: Form[str] = "", rights: Form[bool] = False,
           pdf: File[UploadedFile] = None):
    """A new material from a Word document (.docx): a draft, sellable (`rights`: the uploader declares they hold
    the rights), its chapters from the document's "Heading 1" titles. `pdf`: the PDF exported from it, which
    students download (it can be added later)."""
    if not is_teacher(request.user):
        return Status(403, {"detail": _("Only teachers have materials to manage.")})
    if not rights:
        return Status(422, {"detail": _("Confirm that you hold the rights to publish this material.")})
    try:
        result = upload_material(file, owner=request.user, title=title, uploaded_pdf=pdf)
    except UploadError as e:
        record(Kind.UPLOAD_REJECTED, request, file=file.name, size=file.size, pdf=pdf.name if pdf else None,
               reason=str(e), via="materials")
        return Status(422, {"detail": str(e)})
    record(Kind.MATERIAL_UPLOADED, request, material=result.material.pk, name=result.material.title,
           chapters=result.version.chapters.count(), file=file.name, size=file.size, pdf=pdf.name if pdf else None)
    material = Material.objects.select_related("owner", "current").get(pk=result.material.pk)
    return Status(201, {"material": teaching_material_out(material, False),
                        "chapters": result.version.chapters.count(), "warnings": result.warnings[:20]})


class TeachingMaterialIn(Schema):
    title: str | None = SchemaField(None, min_length=1, max_length=200)
    status: Literal["published"] | None = SchemaField(None, description="Publishing can't be undone: students "
                                                                        "keep what they were given")


@router.patch("/teaching/materials/{material_id}", response={200: TeachingMaterialOut, 404: Error})
def update(request, material_id: int, data: TeachingMaterialIn):
    m = _material(request, material_id)
    if data.title is not None:
        m.title = data.title.strip() or m.title
    if data.status is not None:
        m.status = data.status
    m.save(update_fields=["title", "status"])
    return Status(200, teaching_material_out(m, request.user.is_superuser))


class MaterialVersionCounts(Schema):
    unchanged: int = 0
    changed: int = 0
    new: int = 0
    removed: int = SchemaField(0, description="Chapters not in this version: students reading one start over at "
                                              "the first chapter")


class MaterialVersionChapters(Schema):
    changed: list[str] = []
    new: list[str] = []
    removed: list[str] = []


class MaterialVersionOut(Schema):
    id: int
    number: int | None = SchemaField(description="1, 2, …; null for a preview not applied yet")
    status: Literal["pending", "applied"]
    uploaded_at: datetime
    applied_at: datetime | None
    uploaded_by: str | None
    chapters: int
    words: int
    counts: MaterialVersionCounts = SchemaField(description="Against the version current when it was uploaded")
    changed: MaterialVersionChapters = SchemaField(description="The chapters' titles, by kind of change")
    warnings: list[str]
    has_document: bool
    has_pdf: bool = SchemaField(description="The PDF exported from it, which students download once it's applied")
    pdf_pages: int


def version_out(v: MaterialVersion) -> dict:
    changes = v.changes or {}
    return {"id": v.pk, "number": v.number, "status": v.status, "uploaded_at": v.uploaded_at,
            "applied_at": v.applied_at, "uploaded_by": v.uploaded_by.display_name if v.uploaded_by else None,
            "chapters": v.n_chapters if hasattr(v, "n_chapters") else v.chapters.count(),
            "words": v.words, "counts": changes.get("counts", {}), "changed": changes.get("chapters", {}),
            "warnings": v.warnings, "has_document": document_path(v) is not None,
            "has_pdf": pdf_path(v) is not None, "pdf_pages": v.pdf_pages}


def _version(request, material_id: int, version_id: int) -> MaterialVersion:
    return get_object_or_404(_material(request, material_id).versions.select_related("uploaded_by", "material"),
                             pk=version_id)


@router.get("/teaching/materials/{material_id}/versions", response={200: list[MaterialVersionOut], 404: Error})
def versions(request, material_id: int):
    """The material's history, newest first; a preview not applied yet comes first."""
    m = _material(request, material_id)
    return Status(200, [version_out(v) for v in m.versions.select_related("uploaded_by")
                        .annotate(n_chapters=Count("chapters")).order_by("-uploaded_at")])


@router.post("/teaching/materials/{material_id}/versions",
             response={201: MaterialVersionOut, 404: Error, 422: Error})
def new_version(request, material_id: int, file: File[UploadedFile], rights: Form[bool] = False,
                pdf: File[UploadedFile] = None):
    """A new version: a preview of what it changes, chapter by chapter; students keep reading the current one
    until it is applied. It replaces an earlier preview. `pdf`: the PDF exported from it (it can be added later)."""
    m = _material(request, material_id)
    if not rights:
        return Status(422, {"detail": _("Confirm that you hold the rights to publish this material.")})
    try:
        version = preview_version(file, material=m, user=request.user, uploaded_pdf=pdf)
    except UploadError as e:
        record(Kind.UPLOAD_REJECTED, request, material=m.pk, file=file.name, size=file.size,
               pdf=pdf.name if pdf else None, reason=str(e), via="materials")
        return Status(422, {"detail": str(e)})
    record(Kind.VERSION_UPLOADED, request, material=m.pk, name=m.title, version=version.pk, applied=False,
           file=file.name, size=file.size, pdf=pdf.name if pdf else None)
    return Status(201, version_out(MaterialVersion.objects.select_related("uploaded_by").get(pk=version.pk)))


@router.post("/teaching/materials/{material_id}/versions/{version_id}/apply",
             response={200: MaterialVersionOut, 404: Error, 422: Error})
def apply(request, material_id: int, version_id: int):
    """Students read this version from now on; where they stopped follows the chapters by title."""
    version = _version(request, material_id, version_id)
    try:
        apply_version(version)
    except UploadError as e:
        return Status(422, {"detail": str(e)})
    record(Kind.VERSION_APPLIED, request, material=material_id, name=version.material.title, version=version.pk)
    return Status(200, version_out(MaterialVersion.objects.select_related("uploaded_by").get(pk=version.pk)))


@router.delete("/teaching/materials/{material_id}/versions/{version_id}", response={204: None, 404: Error, 422: Error})
def cancel(request, material_id: int, version_id: int):
    version = _version(request, material_id, version_id)
    try:
        cancel_version(version)
    except UploadError as e:
        return Status(422, {"detail": str(e)})
    record(Kind.VERSION_CANCELLED, request, material=material_id, version=version_id)
    return Status(204, None)


@router.get("/teaching/materials/{material_id}/versions/{version_id}/document", response={404: Error})
def document(request, material_id: int, version_id: int):
    """The version's .docx, as it was uploaded."""
    version = _version(request, material_id, version_id)
    if (path := document_path(version)) is None:
        return Status(404, {"detail": _("This version's file wasn't kept.")})
    return FileResponse(path.open("rb"), as_attachment=True,
                        filename=_filename(version.material.title, "docx", version.number),
                        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@router.post("/teaching/materials/{material_id}/versions/{version_id}/pdf",
             response={200: MaterialVersionOut, 404: Error, 422: Error})
def upload_pdf(request, material_id: int, version_id: int, file: File[UploadedFile], rights: Form[bool] = False):
    """Give a version the PDF exported from its document, or replace the one it has: once the version is applied,
    students download it, with their name on every page."""
    version = _version(request, material_id, version_id)
    if not rights:
        return Status(422, {"detail": _("Confirm that you hold the rights to publish this material.")})
    try:
        attach_pdf(version, file)
    except UploadError as e:
        record(Kind.UPLOAD_REJECTED, request, material=material_id, version=version_id, file=file.name,
               size=file.size, reason=str(e), via="materials")
        return Status(422, {"detail": str(e)})
    record(Kind.MATERIAL_PDF_UPLOADED, request, material=material_id, name=version.material.title,
           version=version_id, pages=version.pdf_pages, file=file.name, size=file.size)
    return Status(200, version_out(MaterialVersion.objects.select_related("uploaded_by").get(pk=version.pk)))


@router.get("/teaching/materials/{material_id}/versions/{version_id}/pdf", response={404: Error})
def version_pdf(request, material_id: int, version_id: int):
    """The version's PDF, as it was uploaded (no name on it)."""
    version = _version(request, material_id, version_id)
    if (path := pdf_path(version)) is None:
        return Status(404, {"detail": _("This version has no PDF.")})
    return FileResponse(path.open("rb"), as_attachment=True,
                        filename=_filename(version.material.title, "pdf", version.number),
                        content_type="application/pdf")

