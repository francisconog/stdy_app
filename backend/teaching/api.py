"""The teacher's area ("Professor(a)" in the app): a deck owner manages their flashcard decks: upload a new deck
or preview and apply a new version (the deck's history keeps each one), rename, publish or archive, give
students their catalog at a level (every deck they own), see aggregate statistics, and edit their brand (name,
logos and colors; its host and teachers stay with the admins).

Owners see only their own decks (anything else is a 404); admins see every deck. Revoking access stays with the
admins (the admin site), as giving and revoking are kept apart until payments do both. Cards are browsed and
edited in the Flashcards section like any deck: its owner gets the "Edit card" button there
(`Question.can_edit_content`).
"""
from datetime import date, datetime, time
from typing import Literal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.translation import gettext as _
from ninja import Field as SchemaField
from ninja import File, Form, Router, Schema, Status, UploadedFile

from content.decks import (UploadError, apply_version, cancel_version, package_path, preview_version,
                           upload_anki_deck)
from audit.events import record
from audit.models import Kind
from brands import colors
from brands.api import image_response
from brands.models import Brand
from content.models import AccessGrant, DeckVersion, ExamEdition, ItemType, License
from study.stats import user_tz
from teaching.stats import deck_stats, students_of

router = Router(tags=["teaching"])


class Error(Schema):
    detail: str


def is_teacher(user) -> bool:
    return bool(user.is_active and (user.is_superuser or user.is_owner))


def my_decks(user):
    decks = ExamEdition.objects.filter(exam__item_type=ItemType.FLASHCARD)
    return decks if user.is_superuser else decks.filter(owner=user)


def _deck(request, deck_id: int) -> ExamEdition:
    return get_object_or_404(my_decks(request.user).select_related("owner"), pk=deck_id)


# --- decks ---------------------------------------------------------------------------------------------
class TeachingDeckOut(Schema):
    id: int
    exam: str
    edition: str
    title: str
    status: str = SchemaField(description="draft (only you see it; once published, your students keep it, marked as "
                                          "being revised) | published | archived (no new students)")
    in_revision: bool = SchemaField(description="Moved back to draft after being published: students still see it")
    license: str
    students_can_see: bool = SchemaField(description="Its license lets students with access see it (else only "
                                                     "the owner and admins do)")
    cards: int
    students: int = SchemaField(description="Students with active access who have answered its cards, the owner "
                                            "excluded")
    owner: str | None = SchemaField(description="The owner's name: admins see everyone's decks")
    imported_at: datetime


def deck_out(deck: ExamEdition) -> dict:
    return {"id": deck.pk, "exam": deck.exam_id, "edition": deck.edition, "title": deck.title or deck.edition,
            "status": deck.status, "in_revision": deck.in_revision, "license": deck.license,
            "students_can_see": deck.license in License.shareable(),
            "cards": deck.questions.filter(removed=False).count(), "students": students_of(deck).count(),
            "owner": deck.owner.display_name if deck.owner else None, "imported_at": deck.imported_at}


@router.get("/teaching/decks", response={200: list[TeachingDeckOut], 403: Error})
def decks(request):
    if not is_teacher(request.user):
        return Status(403, {"detail": _("Only teachers have decks to manage.")})
    return Status(200, [deck_out(d) for d in my_decks(request.user).select_related("owner").order_by("title", "edition")])


class TeachingDeckIn(Schema):
    title: str | None = SchemaField(None, min_length=1, max_length=200)
    status: Literal["draft", "published", "archived"] | None = None


@router.patch("/teaching/decks/{deck_id}", response={200: TeachingDeckOut, 404: Error})
def update_deck(request, deck_id: int, data: TeachingDeckIn):
    deck = _deck(request, deck_id)
    if data.title is not None:
        deck.title = data.title.strip() or deck.title
    if data.status is not None:
        deck.status = data.status
    deck.save(update_fields=["title", "status"])
    return Status(200, deck_out(deck))


class UploadOut(Schema):
    deck: TeachingDeckOut
    created: bool
    cards: int
    warnings: list[str] = SchemaField(description="Cards skipped or imported with problems (at most 20)")


def _upload(request, file, title: str, deck: ExamEdition | None, rights: bool):
    if not rights:
        return Status(422, {"detail": _("Confirm that you hold the rights to publish this deck.")})
    try:
        result = upload_anki_deck(file, owner=request.user, title=title, deck=deck)
    except UploadError as e:
        record(Kind.UPLOAD_REJECTED, request, file=file.name, size=file.size, reason=str(e), via="teacher's area")
        return Status(422, {"detail": str(e)})
    record(Kind.DECK_UPLOADED, request, deck=result.edition.pk, name=str(result.edition), created=result.created,
           cards=result.cards, file=file.name, size=file.size, via="teacher's area")
    edition = ExamEdition.objects.select_related("owner").get(pk=result.edition.pk)
    return Status(201 if result.created else 200, {"deck": deck_out(edition), "created": result.created,
                                                   "cards": result.cards, "warnings": result.warnings[:20]})


@router.post("/teaching/decks", response={201: UploadOut, 403: Error, 422: Error})
def upload_deck(request, file: File[UploadedFile], title: Form[str] = "", rights: Form[bool] = False):
    """A new deck from an Anki package (.apkg): a draft, sellable (`rights`: the uploader declares they hold the
    rights, as in the admin's upload form)."""
    if not is_teacher(request.user):
        return Status(403, {"detail": _("Only teachers have decks to manage.")})
    return _upload(request, file, title, None, rights)


# --- versions ------------------------------------------------------------------------------------------
class VersionCard(Schema):
    number: int
    uid: str = SchemaField(description="The card's id, for its link (new cards don't have a page yet)")
    excerpt: str


class VersionCounts(Schema):
    unchanged: int = 0
    updated: int = SchemaField(0, description="Statement, explanation or figures changed; same answer")
    answer_changed: int = SchemaField(0, description="Its answer (or annulment) changed")
    new: int = SchemaField(0, description="New cards, and cards back after a version had removed them")
    removed: int = SchemaField(0, description="Not in this version: hidden, their history kept")


class VersionCards(Schema):
    updated: list[VersionCard] = []
    answer_changed: list[VersionCard] = []
    new: list[VersionCard] = []
    removed: list[VersionCard] = []


class DeckVersionOut(Schema):
    id: int
    number: int | None = SchemaField(description="1, 2, …; null for a preview not applied yet")
    status: Literal["pending", "applied"]
    uploaded_at: datetime
    applied_at: datetime | None
    uploaded_by: str | None
    counts: VersionCounts
    cards: VersionCards = SchemaField(description="The changed cards (at most 200 per kind): previews only")
    overwritten_edits: int = SchemaField(description="Cards edited in the app that this version overwrites")
    warnings: list[str] = SchemaField(description="Cards skipped or read with problems (at most 20)")
    has_package: bool = SchemaField(description="Its .apkg can be downloaded (not for versions from before the "
                                                "history was kept)")


def version_out(v: DeckVersion) -> dict:
    changes = v.changes or {}
    return {"id": v.pk, "number": v.number, "status": v.status, "uploaded_at": v.uploaded_at,
            "applied_at": v.applied_at, "uploaded_by": v.uploaded_by.display_name if v.uploaded_by else None,
            "counts": changes.get("counts", {}), "cards": changes.get("cards", {}),
            "overwritten_edits": changes.get("overwritten_edits", 0), "warnings": changes.get("warnings", []),
            "has_package": bool(v.package)}


def _version(request, deck_id: int, version_id: int) -> DeckVersion:
    return get_object_or_404(_deck(request, deck_id).versions.select_related("uploaded_by", "edition"),
                             pk=version_id)


@router.get("/teaching/decks/{deck_id}/versions", response={200: list[DeckVersionOut], 404: Error})
def versions(request, deck_id: int):
    """The deck's history, newest first; a preview not applied yet comes first."""
    deck = _deck(request, deck_id)
    return Status(200, [version_out(v) for v in deck.versions.select_related("uploaded_by")])


@router.post("/teaching/decks/{deck_id}/versions", response={201: DeckVersionOut, 404: Error, 422: Error})
def new_version(request, deck_id: int, file: File[UploadedFile], rights: Form[bool] = False,
                apply: Form[bool] = False):
    """A new version of a deck: applied at once (`apply`, one click), or else a preview of what it would change,
    card by card, with nothing changed until it's applied. A preview replaces an earlier one of the deck."""
    deck = _deck(request, deck_id)
    if not rights:
        return Status(422, {"detail": _("Confirm that you hold the rights to publish this deck.")})
    try:
        version = preview_version(file, deck=deck, user=request.user)
        if apply:
            apply_version(version)
    except UploadError as e:
        record(Kind.UPLOAD_REJECTED, request, deck=deck.pk, file=file.name, size=file.size, reason=str(e),
               via="teacher's area")
        return Status(422, {"detail": str(e)})
    record(Kind.VERSION_UPLOADED, request, deck=deck.pk, name=str(deck), version=version.pk, applied=apply,
           file=file.name, size=file.size)
    return Status(201, version_out(DeckVersion.objects.select_related("uploaded_by").get(pk=version.pk)))


@router.post("/teaching/decks/{deck_id}/versions/{version_id}/apply",
             response={200: DeckVersionOut, 404: Error, 422: Error})
def apply(request, deck_id: int, version_id: int):
    """The deck becomes this version: like a catalog, it replaces the cards (edits made in the app included);
    cards keep their numbers, so students keep their progress; cards it doesn't have are hidden."""
    version = _version(request, deck_id, version_id)
    try:
        apply_version(version)
    except UploadError as e:
        return Status(422, {"detail": str(e)})
    record(Kind.VERSION_APPLIED, request, deck=version.edition_id, name=str(version.edition), version=version.pk)
    return Status(200, version_out(DeckVersion.objects.select_related("uploaded_by").get(pk=version.pk)))


@router.delete("/teaching/decks/{deck_id}/versions/{version_id}", response={204: None, 404: Error, 422: Error})
def cancel(request, deck_id: int, version_id: int):
    """Drop a preview. Applied versions stay in the history."""
    version = _version(request, deck_id, version_id)
    try:
        cancel_version(version)
    except UploadError as e:
        return Status(422, {"detail": str(e)})
    record(Kind.VERSION_CANCELLED, request, deck=deck_id, version=version_id)
    return Status(204, None)


@router.get("/teaching/decks/{deck_id}/versions/{version_id}/package", response={404: Error})
def package(request, deck_id: int, version_id: int):
    """The version's .apkg, as it was uploaded: to keep, or to upload again and go back to it."""
    version = _version(request, deck_id, version_id)
    if (path := package_path(version)) is None:
        return Status(404, {"detail": _("This version's file wasn't kept.")})
    name = f"{version.edition.edition}-v{version.number}.apkg" if version.number else f"{version.edition.edition}.apkg"
    return FileResponse(path.open("rb"), as_attachment=True, filename=name, content_type="application/octet-stream")


# --- students: the teacher's catalog ---------------------------------------------------------------------
class TeachingStudentOut(Schema):
    name: str
    username: str
    level: Literal[1, 2, 3] = SchemaField(description="1 flashcards, 2 adds materials, 3 adds schedules: the "
                                                      "highest of the student's active grants")
    since: datetime
    expires_at: datetime | None = SchemaField(description="When that level ends; null: no end")
    teacher: str | None = SchemaField(description="Whose catalog: admins see every teacher's students")


class TeachingStudentIn(Schema):
    student: str = SchemaField(min_length=1, max_length=254, description="The student's exact username or e-mail")
    level: Literal[1, 2, 3] = SchemaField(1, description="1 flashcards, 2 adds materials, 3 adds schedules")
    expires_at: date | None = SchemaField(None, description="Last day of access; empty: no end")


def student_out(grant: AccessGrant, admin: bool) -> dict:
    return {"name": grant.user.display_name, "username": grant.user.username, "level": grant.level,
            "since": grant.created_at, "expires_at": grant.expires_at,
            "teacher": grant.teacher.display_name if admin else None}


def _highest(grants) -> list[AccessGrant]:
    """One per student and catalog: their highest level (the latest end among grants at it). An upgrade is a new
    grant at the higher level, so the lower one may still be active."""
    def rank(g: AccessGrant):  # the level, then no end, then the latest end
        return g.level, g.expires_at is None, g.expires_at or g.created_at

    best: dict[tuple[int, int], AccessGrant] = {}
    for g in grants:
        key = (g.user_id, g.teacher_id)
        if key not in best or rank(g) > rank(best[key]):
            best[key] = g
    return sorted(best.values(), key=lambda g: g.created_at, reverse=True)


@router.get("/teaching/students", response={200: list[TeachingStudentOut], 403: Error})
def students(request):
    """Who has the teacher's catalog, and at which level (not what they studied: statistics are aggregate only).
    Admins see every teacher's students."""
    if not is_teacher(request.user):
        return Status(403, {"detail": _("Only teachers have decks to manage.")})
    grants = AccessGrant.objects.active().filter(teacher__isnull=False).select_related("user", "teacher")
    if not request.user.is_superuser:
        grants = grants.filter(teacher=request.user)
    return Status(200, [student_out(g, request.user.is_superuser) for g in _highest(grants)])


@router.post("/teaching/students", response={201: TeachingStudentOut, 403: Error, 422: Error})
def add_student(request, data: TeachingStudentIn):
    """Give a student the teacher's catalog at a level: every deck she owns (decks published later included).
    A higher level than the student has is an upgrade, given as a new grant."""
    if not request.user.is_owner:
        return Status(403, {"detail": _("Only a deck owner has a catalog: admins give access in the admin.")})
    value = data.student.strip()
    user = get_user_model().objects.filter(Q(username=value) | Q(email__iexact=value), is_active=True).first()
    if user is None:
        return Status(422, {"detail": _("No active account with that username or e-mail.")})
    if user.pk == request.user.pk:
        return Status(422, {"detail": _("That's your own account.")})
    if AccessGrant.objects.active().filter(user=user, teacher=request.user, level__gte=data.level).exists():
        return Status(422, {"detail": _("%(name)s already has your catalog at this level or above.")
                            % {"name": user.username}})
    expires_at = None
    if data.expires_at:
        expires_at = datetime.combine(data.expires_at, time.max, tzinfo=user_tz(request.user))
        if expires_at <= timezone.now():
            return Status(422, {"detail": _("The end date must be in the future.")})
    grant = AccessGrant.objects.create(user=user, teacher=request.user, level=data.level, granted_by=request.user,
                                       expires_at=expires_at)
    record(Kind.GRANT_GIVEN, request, grant=grant.pk, catalog=request.user.pk, name=grant.target, level=data.level,
           student=user.username, expires_at=expires_at, via="teacher's area")
    return Status(201, student_out(grant, False))


# --- statistics ----------------------------------------------------------------------------------------
class DayCount(Schema):
    day: date
    answers: int


class HardCard(Schema):
    uid: str
    number: int
    excerpt: str
    answers: int
    wrong_rate: float


class SubjectStat(Schema):
    id: str
    names: dict[str, str]
    answers: int
    correct_rate: float | None


class DeckStatsOut(Schema):
    """Aggregates over the deck's students; empty until it has `min_students` of them."""
    students: int
    min_students: int
    available: bool
    active_7d: int | None = SchemaField(description="Students who answered in the last 7 days")
    active_30d: int | None
    answers_30d: int | None
    correct_rate_30d: float | None = SchemaField(description="0–1, over graded answers")
    per_day: list[DayCount] = SchemaField(description="Answers per day, the last 30 days, in the viewer's days")
    hardest: list[HardCard] = SchemaField(description="Cards answered wrong most often (at least 3 answers)")
    subjects: list[SubjectStat]


@router.get("/teaching/decks/{deck_id}/stats", response={200: DeckStatsOut, 404: Error})
def stats(request, deck_id: int):
    return Status(200, deck_stats(_deck(request, deck_id), request.user))


# --- the brand -----------------------------------------------------------------------------------------
def my_brands(user):
    """The brands a user may edit: those listing them as a teacher; admins every one."""
    return Brand.objects.all() if user.is_superuser else Brand.objects.filter(owners=user)


class TeachingBrandOut(Schema):
    id: int
    host: str = SchemaField(description="Where students open it (set by the admins with the deploy)")
    name: str
    logo_url: str | None
    logo_dark_url: str | None = SchemaField(description="Its logo for dark backgrounds; null without one")
    icon_url: str | None = SchemaField(description="The icon uploaded; null without one (the tab and the home "
                                                   "screen then show its initial on the top bar's color)")
    accent: str
    accent_dark: str
    topbar: str
    palette: dict[str, str] = SchemaField(description="The CSS custom properties its colors give (as /api/brand)")


def brand_out(brand: Brand) -> dict:
    url = f"/api/teaching/brands/{brand.pk}/%s?v={int(brand.updated_at.timestamp())}"
    return {"id": brand.pk, "host": brand.host, "name": brand.name,
            "logo_url": url % "logo" if brand.logo else None,
            "logo_dark_url": url % "logo-dark" if brand.logo and brand.logo_dark else None,
            "icon_url": url % "icon" if brand.icon else None,
            "accent": brand.accent, "accent_dark": brand.accent_dark, "topbar": brand.topbar,
            "palette": brand.palette()}


class TeachingBrandError(Schema):
    detail: str
    fields: dict[str, str] = SchemaField(description="What's wrong, by field (name, logo, logo_dark, icon, "
                                                     "accent, accent_dark, topbar)")


@router.get("/teaching/brands", response={200: list[TeachingBrandOut], 403: Error})
def brands(request):
    if not is_teacher(request.user):
        return Status(403, {"detail": _("Only teachers have decks to manage.")})
    return Status(200, [brand_out(b) for b in my_brands(request.user)])


@router.get("/teaching/brands/{brand_id}/logo", include_in_schema=False)
def brand_logo(request, brand_id: int):
    return image_response(get_object_or_404(my_brands(request.user), pk=brand_id).logo)


@router.get("/teaching/brands/{brand_id}/logo-dark", include_in_schema=False)
def brand_logo_dark(request, brand_id: int):
    brand = get_object_or_404(my_brands(request.user), pk=brand_id)
    return image_response(brand.logo_dark if brand.logo else None)


@router.get("/teaching/brands/{brand_id}/icon", include_in_schema=False)
def brand_icon(request, brand_id: int):
    return image_response(get_object_or_404(my_brands(request.user), pk=brand_id).icon)


class TeachingPaletteIn(Schema):
    accent: str
    accent_dark: str
    topbar: str


class TeachingPaletteOut(Schema):
    palette: dict[str, str] = SchemaField(description="The CSS custom properties these colors give; empty when one "
                                                      "isn't a color")
    problems: dict[str, str] = SchemaField(description="What makes them unreadable, by field; empty when they "
                                                       "can be saved")


@router.post("/teaching/brands/palette", response={200: TeachingPaletteOut, 403: Error})
def check_palette(request, data: TeachingPaletteIn):
    """The palette three colors give and what's unreadable in it, for the brand page's preview: nothing is saved."""
    if not is_teacher(request.user):
        return Status(403, {"detail": _("Only teachers have decks to manage.")})
    picked = [c.strip().lower() for c in (data.accent, data.accent_dark, data.topbar)]
    problems = colors.problems(*picked)
    malformed = any(not colors.HEX.match(c) for c in picked)
    return Status(200, {"palette": {} if malformed else colors.palette(*picked), "problems": problems})


def _image(upload: UploadedFile) -> UploadedFile:
    """The upload, if it is an image Pillow can read (the admin's form checks the same)."""
    from PIL import Image

    try:
        Image.open(upload).verify()
    except Exception:
        raise ValidationError(_("This file isn't an image: use PNG, JPEG or WebP.")) from None
    upload.seek(0)
    return upload


@router.post("/teaching/brands/{brand_id}",
             response={200: TeachingBrandOut, 404: Error, 422: TeachingBrandError})
def save_brand(request, brand_id: int, name: Form[str], accent: Form[str], accent_dark: Form[str],
               topbar: Form[str], logo: File[UploadedFile] = None, logo_dark: File[UploadedFile] = None,
               icon: File[UploadedFile] = None, remove_logo: Form[bool] = False,
               remove_logo_dark: Form[bool] = False, remove_icon: Form[bool] = False):
    """Save the brand's name, colors, logos and icon (a new file replaces one; `remove_*` takes it away). Checked
    like the admin checks it: readable colors in both themes, images up to 1 MB, a square icon."""
    brand = get_object_or_404(my_brands(request.user), pk=brand_id)
    before = {f: getattr(brand, f) for f in ("name", "accent", "accent_dark", "topbar")}
    before.update(logo=brand.logo.name, logo_dark=brand.logo_dark.name, icon=brand.icon.name)
    brand.name, brand.accent, brand.accent_dark, brand.topbar = name.strip(), accent, accent_dark, topbar
    problems: dict[str, list[str]] = {}
    for field, upload, remove in (("logo", logo, remove_logo), ("logo_dark", logo_dark, remove_logo_dark),
                                  ("icon", icon, remove_icon)):
        if upload is not None:
            try:
                setattr(brand, field, _image(upload))
            except ValidationError as e:
                problems[field] = e.messages
        elif remove:
            setattr(brand, field, "")
    try:
        brand.full_clean(exclude=list(problems))
    except ValidationError as e:
        problems.update(e.message_dict)
    if problems:
        fields = {f: " ".join(m) for f, m in problems.items()}
        return Status(422, {"detail": next(iter(fields.values())), "fields": fields})
    brand.save()
    after = {f: getattr(brand, f) for f in ("name", "accent", "accent_dark", "topbar")}
    after.update(logo=brand.logo.name, logo_dark=brand.logo_dark.name, icon=brand.icon.name)
    changed = [f for f in after if after[f] != before[f]]
    if changed:
        record(Kind.BRAND_CHANGED, request, brand=brand.pk, host=brand.host, changed=changed)
    return Status(200, brand_out(brand))
