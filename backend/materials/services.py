"""Uploading a material and its versions: a .docx becomes chapters (convert.py), kept with its file under
<INGEST_DATA_DIR>/materials/uploads/<random>.docx (outside MEDIA_ROOT: only its owner downloads it), its images
in MEDIA_ROOT/materials/<material>/<version>/ (served like question figures: content/views.py). The PDF exported
from the same document (pdf.py), uploaded with it or added later, is kept beside it as <random>.pdf: students
download it through the API, with their name on every page.

The first upload of a material is applied at once (there is nothing to compare it with); a later one is a
preview of what it changes, chapter by chapter (matched by title), until its owner applies it. A preview
replaces an earlier one. Applying refuses a preview made before another version was applied."""
import hashlib
import uuid
from dataclasses import dataclass
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from django.utils.translation import gettext as _

from content.models import License
from materials import pdf
from materials.convert import MAX_UPLOAD_BYTES, ConvertError, Converted, convert
from materials.models import Chapter, Material, MaterialImage, MaterialVersion

UPLOADS = Path("materials") / "uploads"


class UploadError(Exception):
    """The upload can't be used; the message says why, in the user's language."""


@dataclass
class UploadResult:
    material: Material
    version: MaterialVersion
    warnings: list[str]


def _data_dir() -> Path:
    return Path(settings.INGEST_DATA_DIR)


def _receive(uploaded) -> tuple[bytes, Converted, str]:
    """Read, check and convert an upload, and keep the file; returns its bytes, chapters and stored path."""
    if not uploaded.name.lower().endswith(".docx"):
        raise UploadError(_("Upload a Word document (.docx)."))
    if uploaded.size > MAX_UPLOAD_BYTES:
        raise UploadError(_("The file is larger than %(mb)d MB.") % {"mb": MAX_UPLOAD_BYTES // 2**20})
    data = uploaded.read()
    try:
        converted = convert(data)
    except ConvertError as e:
        raise UploadError(str(e)) from None
    folder = _data_dir() / UPLOADS
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{uuid.uuid4().hex}.docx"
    path.write_bytes(data)
    return data, converted, path.relative_to(_data_dir()).as_posix()


def _receive_pdf(uploaded) -> tuple[str, int]:
    """Read and check the PDF exported from the document, and keep it; returns its stored path and pages."""
    if not uploaded.name.lower().endswith(".pdf"):
        raise UploadError(_("Upload the PDF exported from the same document (.pdf)."))
    if uploaded.size > pdf.MAX_PDF_BYTES:
        raise UploadError(_("The PDF is larger than %(mb)d MB.") % {"mb": pdf.MAX_PDF_BYTES // 2**20})
    data = uploaded.read()
    try:
        pages = pdf.check(data)
    except pdf.PdfError as e:
        raise UploadError(str(e)) from None
    folder = _data_dir() / UPLOADS
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{uuid.uuid4().hex}.pdf"
    path.write_bytes(data)
    return path.relative_to(_data_dir()).as_posix(), pages


def _stored(relative: str) -> Path | None:
    path = _data_dir() / relative
    return path if relative and path.is_file() else None


def document_path(version: MaterialVersion) -> Path | None:
    """The version's .docx on disk, if it is there."""
    return _stored(version.document)


def pdf_path(version: MaterialVersion) -> Path | None:
    """The version's PDF on disk, if it has one and it is there."""
    return _stored(version.pdf)


def licence_line(user) -> str:
    """Whom a downloaded copy was licensed to: their full name (else what the app calls them) and e-mail."""
    profile = getattr(user, "profile", None)  # none yet: Django's "does not exist" is an AttributeError
    name = (profile.full_name.strip() if profile else "") or user.display_name
    if user.email:
        return _("Licensed to %(name)s · %(email)s") % {"name": name, "email": user.email}
    return _("Licensed to %(name)s") % {"name": name}


def licensed_copy(version: MaterialVersion, user) -> bytes | None:
    """The version's PDF with `user`'s name and e-mail at the foot of every page; None without a PDF."""
    path = pdf_path(version)
    return pdf.stamp(path.read_bytes(), licence_line(user)) if path else None


def attach_pdf(version: MaterialVersion, uploaded) -> MaterialVersion:
    """Give a version its PDF, or replace the one it has (an applied version too: students download the new one
    from then on)."""
    relative, pages = _receive_pdf(uploaded)
    old = pdf_path(version)
    version.pdf, version.pdf_pages = relative, pages
    try:
        version.save(update_fields=["pdf", "pdf_pages"])
    except Exception:
        (_data_dir() / relative).unlink(missing_ok=True)
        raise
    if old:
        old.unlink(missing_ok=True)
    return version


def _changes(old: MaterialVersion | None, new: Converted) -> dict:
    before = {c.key: c for c in old.chapters.all()} if old else {}
    kinds: dict[str, list[str]] = {"changed": [], "new": [], "removed": []}
    unchanged = 0
    for c in new.chapters:
        if c.key not in before:
            kinds["new"].append(c.title)
        elif before[c.key].body != c.body:
            kinds["changed"].append(c.title)
        else:
            unchanged += 1
    kept = {c.key for c in new.chapters}
    kinds["removed"] = [c.title for k, c in before.items() if k not in kept]
    return {"counts": {"unchanged": unchanged, **{k: len(v) for k, v in kinds.items()}}, "chapters": kinds}


def _save(material: Material, converted: Converted, document: str, user, pdf_file: str = "",
          pdf_pages: int = 0) -> MaterialVersion:
    version = MaterialVersion.objects.create(
        material=material, uploaded_by=user, document=document, pdf=pdf_file, pdf_pages=pdf_pages,
        words=converted.words,
        based_on=material.current.number if material.current else None,
        changes=_changes(material.current, converted), warnings=converted.warnings[:20])
    Chapter.objects.bulk_create(
        Chapter(version=version, position=i, key=c.key, title=c.title[:300], body=c.body, words=c.words,
                headings=c.headings) for i, c in enumerate(converted.chapters, 1))
    for name, blob in converted.images.items():
        image = MaterialImage(version=version, name=name, digest=hashlib.sha256(blob).hexdigest()[:16])
        image.file.save(name, ContentFile(blob), save=True)
    return version


def _drop_files(version: MaterialVersion) -> None:
    for image in version.images.all():
        image.file.delete(save=False)
    for path in (document_path(version), pdf_path(version)):
        if path:
            path.unlink(missing_ok=True)


def _receive_both(uploaded, uploaded_pdf) -> tuple[Converted, list[str], str, int]:
    """The document and, if given, its PDF, both checked before either is kept; returns the chapters, the files
    kept (the .docx first), and the PDF's path and pages ("" and 0 without one)."""
    _data, converted, document = _receive(uploaded)
    if uploaded_pdf is None:
        return converted, [document], "", 0
    try:
        relative, pages = _receive_pdf(uploaded_pdf)
    except Exception:
        (_data_dir() / document).unlink(missing_ok=True)
        raise
    return converted, [document, relative], relative, pages


def _forget(files: list[str]) -> None:
    for relative in files:
        (_data_dir() / relative).unlink(missing_ok=True)


def upload_material(uploaded, *, owner, title: str = "", uploaded_pdf=None) -> UploadResult:
    """A new material owned by `owner`: a draft, sellable (the caller checks the rights were declared), its
    first version applied at once, with its PDF if one is given. Without a title, it is named after the file."""
    converted, files, relative, pages = _receive_both(uploaded, uploaded_pdf)
    try:
        with transaction.atomic():
            name = title.strip() or Path(uploaded.name).stem.replace("_", " ").strip() or "Material"
            material = Material.objects.create(owner=owner, title=name[:200], license=License.SELLABLE)
            version = _save(material, converted, files[0], owner, relative, pages)
            _apply(material, version)
    except Exception:
        _forget(files)
        raise
    return UploadResult(material, version, converted.warnings)


def preview_version(uploaded, *, material: Material, user, uploaded_pdf=None) -> MaterialVersion:
    """A new version of `material`, not applied yet: what it would change. It replaces an earlier preview."""
    converted, files, relative, pages = _receive_both(uploaded, uploaded_pdf)
    try:
        with transaction.atomic():
            for old in material.versions.filter(status=MaterialVersion.Status.PENDING):
                cancel_version(old)
            return _save(material, converted, files[0], user, relative, pages)
    except Exception:
        _forget(files)
        raise


def _apply(material: Material, version: MaterialVersion) -> None:
    number = (material.versions.aggregate(n=Max("number"))["n"] or 0) + 1
    version.status, version.number, version.applied_at = MaterialVersion.Status.APPLIED, number, timezone.now()
    version.save(update_fields=["status", "number", "applied_at"])
    material.current = version
    material.save(update_fields=["current"])


def apply_version(version: MaterialVersion) -> MaterialVersion:
    """Students read this version from now on; their reading positions follow the chapters by title."""
    with transaction.atomic():
        version = MaterialVersion.objects.select_for_update().get(pk=version.pk)
        if version.status != MaterialVersion.Status.PENDING:
            raise UploadError(_("This version was already applied."))
        material = Material.objects.select_related("current").get(pk=version.material_id)
        if (material.current.number if material.current else None) != version.based_on:
            raise UploadError(_("Another version was applied since this preview: upload this one again."))
        _apply(material, version)
    return version


def cancel_version(version: MaterialVersion) -> None:
    """Drop a preview, with its files. Applied versions stay in the history."""
    if version.status != MaterialVersion.Status.PENDING:
        raise UploadError(_("Only a preview can be dropped: applied versions stay in the history."))
    _drop_files(version)
    version.delete()
