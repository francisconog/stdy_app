"""Uploading an Anki deck from the admin: the same free steps as the command line (extract, parse, import; never
an LLM), for content owners who don't use the CLI. Cards get no subject: flashcards are scheduled per card and
don't need one.

The uploaded file is checked before anything reads it (extension, size, zip contents), and stored under a name
we choose, never the uploader's. Every package is kept (<INGEST_DATA_DIR>/flashcards/anki_cards/packages/), one
`DeckVersion` per upload: the deck's history. In the teacher's area a new version is applied in one click, or
previewed first (`preview_version`: what it would change, card by card), then applied (`apply_version`) or
cancelled (`cancel_version`) by the deck's owner. A card whose answer a new version changes starts over for its
students (`study.services.restart_cards`).
"""
import hashlib
import shutil
import tempfile
import uuid
import zipfile
from collections import Counter
from contextlib import redirect_stderr
from dataclasses import dataclass, field
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from django.utils.text import slugify
from django.utils.translation import gettext as _

from content.models import DeckStatus, DeckVersion, Exam, ExamEdition, License, Question
from ingest import sources
from ingest.paths import Paths, write_json
from ingest.sources.anki_cards import CARDS, deck_title
from ingest.sources.anki_cards.apkg import Package, PackageError
from ingest.sources.base import ExtractOptions

SOURCE = "anki_cards"
PACKAGES = "packages"  # every uploaded .apkg, kept: <INGEST_DATA_DIR>/flashcards/anki_cards/packages/<random>.apkg
CHANGES = ("unchanged", "updated", "answer_changed", "new", "removed")
MAX_LISTED = 200  # cards listed per kind of change in a preview (the counts are exact)
MAX_UPLOAD_BYTES = 200 * 1024 * 1024  # the .apkg itself
MAX_UNPACKED_BYTES = 1024 * 1024 * 1024  # everything inside it (zip bombs)
MAX_ENTRIES = 50_000
MAX_RATIO = 200  # a file inside may expand at most this much


class UploadError(ValueError):
    """The deck can't be imported; the message is meant for the uploader."""


@dataclass
class UploadResult:
    edition: ExamEdition
    created: bool
    cards: int
    warnings: list[str] = field(default_factory=list)


def check_package(path: Path) -> None:
    """Reject anything that isn't a reasonable .apkg before parsing it."""
    if path.stat().st_size > MAX_UPLOAD_BYTES:
        raise UploadError(_("The file is larger than %(mb)d MB.") % {"mb": MAX_UPLOAD_BYTES // 2**20})
    if not zipfile.is_zipfile(path):
        raise UploadError(_("This is not an Anki package (.apkg): export the deck from Anki."))
    with zipfile.ZipFile(path) as z:
        entries = z.infolist()
        if len(entries) > MAX_ENTRIES:
            raise UploadError(_("The package has too many files."))
        if sum(e.file_size for e in entries) > MAX_UNPACKED_BYTES:
            raise UploadError(_("The package unpacks to more than %(mb)d MB.") % {"mb": MAX_UNPACKED_BYTES // 2**20})
        if any(e.compress_size and e.file_size / e.compress_size > MAX_RATIO for e in entries):
            raise UploadError(_("The package has a suspiciously compressed file."))


def new_edition_name(title: str) -> str:
    """A unique edition id for a new deck, from its title ("Direito Penal" -> "direito_penal"). Underscores, not
    hyphens: the CLI reads "a-b" as a range of editions."""
    base = slugify(title).replace("-", "_")[:40] or "deck"
    taken = set(ExamEdition.objects.filter(exam_id=SOURCE).values_list("edition", flat=True))
    name, n = base, 2
    while name in taken:
        name, n = f"{base}_{n}", n + 1
    return name


def _receive(uploaded, data_dir: Path) -> Path:
    """Check an uploaded .apkg and keep it among the deck packages (under a name we choose); returns its path."""
    if not uploaded.name.lower().endswith(".apkg"):
        raise UploadError(_("Upload an Anki package (.apkg)."))
    if uploaded.size > MAX_UPLOAD_BYTES:
        raise UploadError(_("The file is larger than %(mb)d MB.") % {"mb": MAX_UPLOAD_BYTES // 2**20})
    folder = _paths(data_dir).exam_dir / PACKAGES
    folder.mkdir(parents=True, exist_ok=True)
    package = folder / f"{uuid.uuid4().hex}.apkg"
    with package.open("wb") as out:
        for chunk in uploaded.chunks():
            out.write(chunk)
    try:
        check_package(package)
        try:
            notes = Package(package).notes
        except (PackageError, zipfile.BadZipFile, KeyError, ValueError) as e:
            raise UploadError(str(e)) from None
        except Exception:  # a corrupt collection (sqlite) and the like
            raise UploadError(_("The deck can't be read: export it again from Anki.")) from None
        if not notes:
            raise UploadError(_("The deck has no cards."))
    except UploadError:
        package.unlink()
        raise
    return package


def _extract(name: str, package: Path, paths: Paths, previous_cards: Path | None = None) -> dict:
    """The free ingest steps for one deck: the package into raw/<name>/, then extract and parse. A previous
    cards.json keeps the cards' numbers (they follow the Anki note)."""
    source = sources.get(SOURCE)
    raw = paths.raw(name)
    raw.mkdir(parents=True, exist_ok=True)
    for old in raw.glob("*.apkg"):
        old.unlink()
    shutil.copy(package, raw / "deck.apkg")
    if previous_cards and previous_cards.is_file() and previous_cards != raw / CARDS:
        shutil.copy(previous_cards, raw / CARDS)
    log = StringIO()
    with redirect_stderr(log):
        source.extract(name, paths, ExtractOptions(questions=True, answers=False, force=True))
    if not source.can_parse(name, paths):
        raise UploadError(_("No cards could be read: %(reason)s") % {"reason": log.getvalue().strip() or "?"})
    exam_data = source.parse(name, paths)
    exam_data["skipped"] = [line.strip() for line in log.getvalue().splitlines() if "skipped" in line]
    return exam_data


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16] if path.is_file() else ""


def compare(deck: ExamEdition, exam_data: dict, paths: Paths) -> dict:
    """What a new version would change in `deck`, card by card (matched by uid, i.e. by number, which follows
    the Anki note): unchanged, updated (statement, explanation or figures), answer changed, new (or back after
    being removed), removed. Also how many cards edited in the app it would overwrite."""
    from content.api import _excerpt  # the lists' excerpt, so a card reads the same everywhere

    current = {q.uid: q for q in deck.questions.prefetch_related("figures")}
    cards = {c: [] for c in CHANGES}
    counts = Counter({c: 0 for c in CHANGES})
    overwritten = 0

    def add(category, number, uid, stem):
        counts[category] += 1
        if category != "unchanged" and len(cards[category]) < MAX_LISTED:
            cards[category].append({"number": number, "uid": uid, "excerpt": _excerpt(stem)})

    seen = set()
    for q in exam_data["questions"]:
        seen.add(q["uid"])
        old = current.get(q["uid"])
        if old is None or old.removed:
            add("new", q["number"], q["uid"], q["stem"])
            continue
        figures = [_digest(paths.exam_dir / f["path"]) for f in q.get("figures") or []]
        if old.answer != q.get("answer") or old.annulled != bool(q.get("annulled")):
            category = "answer_changed"
        elif (old.stem, old.alternatives, old.items) != (q["stem"], q.get("alternatives") or [], q.get("items") or [])\
                or (q.get("explanation") and q["explanation"] != old.explanation) \
                or figures != [f.digest for f in sorted(old.figures.all(), key=lambda f: f.position)]:
            category = "updated"
        else:
            category = "unchanged"
        if category != "unchanged" and (old.locked or old.explanation_updated_by_id):
            overwritten += 1
        add(category, q["number"], q["uid"], q["stem"])
    for q in sorted(current.values(), key=lambda q: q.number):
        if q.uid not in seen and not q.removed:
            add("removed", q.number, q.uid, q.stem)
    return {"counts": dict(counts), "cards": cards, "overwritten_edits": overwritten}


def _latest(deck: ExamEdition) -> int | None:
    return deck.versions.filter(status=DeckVersion.Status.APPLIED).aggregate(n=Max("number"))["n"]


def _import(name: str, package: Path, paths: Paths, *, owner, title: str, deck: ExamEdition | None,
            changes: dict | None = None, version: DeckVersion | None = None) -> UploadResult:
    """Import a checked package as a new deck or a new version of `deck`, and record the version."""
    source = sources.get(SOURCE)
    exam_data = _extract(name, package, paths)
    warnings = exam_data.pop("skipped") + [f"card {q['number']}: {w}" for q in exam_data["questions"]
                                           for w in q.get("warnings", [])]
    write_json(paths.exam(name), exam_data)

    from content.management.commands.import_ingest import Command as Importer  # the CLI's importer, reused

    importer = Importer(stdout=StringIO())
    importer.dry_run, importer.stats, importer.owner = False, Counter(), owner if deck is None else None
    importer.replace = deck is not None  # a new version replaces the deck: edits made in the app, dropped cards
    with transaction.atomic():
        if deck is not None and changes is None:  # straight from the admin: no preview, the history still says
            changes = compare(deck, exam_data, paths)
        current = deck.questions.filter(removed=False) if deck else Question.objects.none()
        answers = {uid: (answer, annulled)
                   for uid, answer, annulled in current.values_list("uid", "answer", "annulled")}
        importer.import_exam(source, paths, {name})
        _restart_changed_answers(answers)
        edition = ExamEdition.objects.select_for_update().get(exam_id=SOURCE, edition=name)
        created = deck is None
        if created:  # the uploader declared they hold the rights: their deck, sellable, not shown until published
            edition.owner, edition.status, edition.license = owner, DeckStatus.DRAFT, License.SELLABLE
            edition.published_at = None  # created as published by the importer: never was
        if title.strip():
            edition.title = title.strip()
        edition.save()
        version = version or DeckVersion(edition=edition, uploaded_by=owner, package=_relative(package))
        version.number, version.status, version.applied_at = (_latest(edition) or 0) + 1, \
            DeckVersion.Status.APPLIED, timezone.now()
        if changes is None:  # a new deck: every card is new
            changes = {"counts": {**{c: 0 for c in CHANGES}, "new": len(exam_data["questions"])}, "cards": {},
                       "overwritten_edits": 0}
        version.changes = {**changes, "cards": {}, "warnings": warnings[:20]}  # the history keeps the counts
        version.save()
    Exam.objects.filter(slug=SOURCE).update(item_type=source.item_type)
    return UploadResult(edition, created, len(exam_data["questions"]), warnings)


def _restart_changed_answers(before: dict) -> None:
    """Cards whose answer (or annulment) the new version changed start over for every student, and say so."""
    from study.services import restart_cards

    changed = [pk for pk, uid, answer, annulled in
               Question.objects.filter(uid__in=before).values_list("pk", "uid", "answer", "annulled")
               if (answer, annulled) != before[uid]]
    if changed:
        now = timezone.now()
        Question.objects.filter(pk__in=changed).update(answer_changed_at=now)
        restart_cards(Question.objects.filter(pk__in=changed), now)


def _data_dir(data_dir: Path | None) -> Path:
    return Path(data_dir or settings.INGEST_DATA_DIR)


def _paths(data_dir: Path) -> Paths:
    return sources.get(SOURCE).paths(data_dir)


def _relative(package: Path) -> str:
    return package.relative_to(_data_dir(None)).as_posix() if package.is_relative_to(_data_dir(None)) \
        else package.as_posix()


def package_path(version: DeckVersion) -> Path | None:
    """The version's .apkg on disk, if it was kept."""
    if not version.package:
        return None
    path = _data_dir(None) / version.package
    return path if path.is_file() else None


def upload_anki_deck(uploaded, *, owner, title: str = "", deck: ExamEdition | None = None,
                     data_dir: Path | None = None) -> UploadResult:
    """Import an uploaded .apkg as a new deck owned by `owner` (a draft until published), or as a new version
    of `deck` straight away (the admin's upload; the teacher's area previews it first: `preview_version`).
    `uploaded` is a Django UploadedFile. Without a `title`, a new deck is named after the Anki deck. The caller
    checks that `owner` may update `deck`."""
    data_dir = _data_dir(data_dir)
    package = _receive(uploaded, data_dir)
    try:
        name = deck.edition if deck else new_edition_name(
            title.strip() or deck_title(Counter(n.deck for n in Package(package).notes).most_common(1)[0][0]))
        return _import(name, package, _paths(data_dir), owner=owner, title=title, deck=deck)
    except Exception:
        package.unlink(missing_ok=True)
        raise


def preview_version(uploaded, *, deck: ExamEdition, user, data_dir: Path | None = None) -> DeckVersion:
    """A new version of `deck`, not applied yet: what it would change (`compare`), worked out on a copy, so the
    deck and its files are untouched. It replaces any earlier preview of the deck."""
    data_dir = _data_dir(data_dir)
    package = _receive(uploaded, data_dir)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            paths = _paths(Path(tmp))
            exam_data = _extract(deck.edition, package, paths,
                                 previous_cards=_paths(data_dir).raw(deck.edition) / CARDS)
            changes = compare(deck, exam_data, paths)
            changes["warnings"] = (exam_data["skipped"] + [f"card {q['number']}: {w}" for q in exam_data["questions"]
                                                           for w in q.get("warnings", [])])[:20]
    except Exception:
        package.unlink(missing_ok=True)
        raise
    for old in deck.versions.filter(status=DeckVersion.Status.PENDING):
        cancel_version(old)
    return DeckVersion.objects.create(edition=deck, uploaded_by=user, based_on=_latest(deck),
                                      package=_relative(package), changes=changes)


def apply_version(version: DeckVersion) -> UploadResult:
    """Apply a previewed version: the deck becomes it, as `upload_anki_deck` would have done."""
    with transaction.atomic():
        version = DeckVersion.objects.select_for_update().select_related("edition").get(pk=version.pk)
        if version.status != DeckVersion.Status.PENDING:
            raise UploadError(_("This version was already applied."))
        deck = version.edition
        if _latest(deck) != version.based_on:
            raise UploadError(_("Another version was applied since this preview: upload this one again."))
        if (package := package_path(version)) is None:
            raise UploadError(_("The uploaded file is gone: upload the version again."))
        return _import(deck.edition, package, _paths(_data_dir(None)), owner=version.uploaded_by, title="",
                       deck=deck, changes=version.changes, version=version)


def cancel_version(version: DeckVersion) -> None:
    """Drop a preview that wasn't applied, with its file. Applied versions stay in the history."""
    if version.status != DeckVersion.Status.PENDING:
        raise UploadError(_("An applied version stays in the deck's history."))
    if path := package_path(version):
        path.unlink()
    version.delete()
