"""Uploading an Anki deck from the admin: the same free steps as the command line (extract, parse, import; never
an LLM), for content owners who don't use the CLI. Cards get no subject: flashcards are scheduled per card and
don't need one.

The uploaded file is checked before anything reads it (extension, size, zip contents), and stored under a name
we choose, never the uploader's.
"""
import shutil
import tempfile
import zipfile
from collections import Counter
from contextlib import redirect_stderr
from dataclasses import dataclass, field
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.utils.text import slugify
from django.utils.translation import gettext as _

from content.models import DeckStatus, Exam, ExamEdition, License
from ingest import sources
from ingest.paths import Paths, write_json
from ingest.sources.anki_cards import deck_title
from ingest.sources.anki_cards.apkg import Package, PackageError
from ingest.sources.base import ExtractOptions

SOURCE = "anki_cards"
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


def upload_anki_deck(uploaded, *, owner, title: str = "", deck: ExamEdition | None = None,
                     data_dir: Path | None = None) -> UploadResult:
    """Import an uploaded .apkg as a new deck owned by `owner` (a draft until published), or as a new version
    of `deck`, which replaces it: cards keep their numbers (matched by their Anki note), so students keep their
    progress; edits made in the app are overwritten; cards the new version doesn't have are removed (hidden,
    history kept). `uploaded` is a Django UploadedFile.
    Without a `title`, a new deck is named after the Anki deck. The caller checks that `owner` may update
    `deck`."""
    if not uploaded.name.lower().endswith(".apkg"):
        raise UploadError(_("Upload an Anki package (.apkg)."))
    if uploaded.size > MAX_UPLOAD_BYTES:
        raise UploadError(_("The file is larger than %(mb)d MB.") % {"mb": MAX_UPLOAD_BYTES // 2**20})
    source = sources.get(SOURCE)
    paths = Paths(SOURCE, data_dir or settings.INGEST_DATA_DIR)

    with tempfile.TemporaryDirectory() as tmp:
        package = Path(tmp) / "deck.apkg"
        with package.open("wb") as out:
            for chunk in uploaded.chunks():
                out.write(chunk)
        check_package(package)
        try:
            notes = Package(package).notes
        except (PackageError, zipfile.BadZipFile, KeyError, ValueError) as e:
            raise UploadError(str(e)) from None
        except Exception:  # a corrupt collection (sqlite) and the like
            raise UploadError(_("The deck can't be read: export it again from Anki.")) from None
        if not notes:
            raise UploadError(_("The deck has no cards."))

        anki_name = deck_title(Counter(n.deck for n in notes).most_common(1)[0][0])
        name = deck.edition if deck else new_edition_name(title.strip() or anki_name)
        raw = paths.raw(name)
        raw.mkdir(parents=True, exist_ok=True)
        for old in raw.glob("*.apkg"):
            old.unlink()
        shutil.copy(package, raw / "deck.apkg")

    log = StringIO()
    with redirect_stderr(log):
        source.extract(name, paths, ExtractOptions(questions=True, answers=False, force=True))
    if not source.can_parse(name, paths):
        raise UploadError(_("No cards could be read: %(reason)s") % {"reason": log.getvalue().strip() or "?"})
    exam_data = source.parse(name, paths)
    write_json(paths.exam(name), exam_data)

    from content.management.commands.import_ingest import Command as Importer  # the CLI's importer, reused

    importer = Importer(stdout=StringIO())
    importer.dry_run, importer.stats, importer.owner = False, Counter(), owner if deck is None else None
    importer.replace = deck is not None  # a new version replaces the deck: edits made in the app, dropped cards
    with transaction.atomic():
        importer.import_exam(source, paths, {name})
        edition = ExamEdition.objects.select_for_update().get(exam_id=SOURCE, edition=name)
        created = deck is None
        if created:  # the uploader declared they hold the rights: their deck, sellable, not shown until published
            edition.owner, edition.status, edition.license = owner, DeckStatus.DRAFT, License.SELLABLE
            edition.published_at = None  # created as published by the importer: never was
        if title.strip():
            edition.title = title.strip()
        edition.save()
    Exam.objects.filter(slug=SOURCE).update(item_type=source.item_type)
    warnings = [f"card {q['number']}: {w}" for q in exam_data["questions"] for w in q.get("warnings", [])]
    skipped = [line.strip() for line in log.getvalue().splitlines() if "skipped" in line]
    return UploadResult(edition, created, len(exam_data["questions"]), skipped + warnings)
