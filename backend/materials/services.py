"""Uploading a material and its versions: a .docx becomes chapters (convert.py), kept with its file under
<INGEST_DATA_DIR>/materials/uploads/<random>.docx (outside MEDIA_ROOT: only its owner downloads it), its images
in MEDIA_ROOT/materials/<material>/<version>/ (served like question figures: content/views.py).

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


def document_path(version: MaterialVersion) -> Path | None:
    """The version's .docx on disk, if it is there."""
    path = _data_dir() / version.document
    return path if version.document and path.is_file() else None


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


def _save(material: Material, converted: Converted, document: str, user) -> MaterialVersion:
    version = MaterialVersion.objects.create(
        material=material, uploaded_by=user, document=document, words=converted.words,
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
    if path := document_path(version):
        path.unlink(missing_ok=True)


def upload_material(uploaded, *, owner, title: str = "") -> UploadResult:
    """A new material owned by `owner`: a draft, sellable (the caller checks the rights were declared), its
    first version applied at once. Without a title, it is named after the file."""
    data, converted, document = _receive(uploaded)
    try:
        with transaction.atomic():
            name = title.strip() or Path(uploaded.name).stem.replace("_", " ").strip() or "Material"
            material = Material.objects.create(owner=owner, title=name[:200], license=License.SELLABLE)
            version = _save(material, converted, document, owner)
            _apply(material, version)
    except Exception:
        (_data_dir() / document).unlink(missing_ok=True)
        raise
    return UploadResult(material, version, converted.warnings)


def preview_version(uploaded, *, material: Material, user) -> MaterialVersion:
    """A new version of `material`, not applied yet: what it would change. It replaces an earlier preview."""
    data, converted, document = _receive(uploaded)
    try:
        with transaction.atomic():
            for old in material.versions.filter(status=MaterialVersion.Status.PENDING):
                cancel_version(old)
            return _save(material, converted, document, user)
    except Exception:
        (_data_dir() / document).unlink(missing_ok=True)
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
