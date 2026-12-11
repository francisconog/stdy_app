"""Load the ingest pipeline's outputs into the database: taxonomy, exams, questions, figures, labels.

    python manage.py import_ingest                       # everything
    python manage.py import_ingest --exam poscomp --edition 2026,2024
    python manage.py import_ingest --dry-run             # report only, nothing saved

Safe to re-run: everything is upserted by its stable id (subject id, question uid). Nothing is deleted.
Edits made in the app win over the files:
  - an edition's license is set from the ingest `rights` only when the edition is first created;
  - questions edited in the admin are `locked` and their content is left alone;
  - labels edited in the app (source=app) are never overwritten.
A new edition gets the owner of the exam's other editions (all one owner; exam questions only), or `--owner`.

A deck's owner uploading a new version (content/decks.py) imports with `replace`: the new version replaces the
deck, like a catalog that changes: edits made in the app are overwritten, and cards it no longer has are
`removed` (hidden from everyone, history kept; back if a later version has them again).
"""
import hashlib
from collections import Counter
from pathlib import Path

import yaml
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from content.models import (Course, Exam, ExamBoard, ExamEdition, Field, Figure, ItemType, Label, License, Question,
                            Subject, figure_path)
from ingest import sources
from ingest.boards import BOARDS
from ingest.core.taxonomy import TaxonomyError, load_taxonomy
from ingest.paths import Paths, parse_editions, read_json

QUESTION_FIELDS = ["number", "kind", "group", "exam_section", "stem", "alternatives", "items", "answer", "annulled",
                   "source_field", "stats", "answers_by_key", "content_hash", "warnings"]


class DryRun(Exception):
    pass


def board(slug: str) -> ExamBoard:
    """The board a source names, created from ingest/boards.py the first time."""
    name, full_name, url = BOARDS[slug]
    return ExamBoard.objects.get_or_create(slug=slug, defaults={"name": name, "full_name": full_name, "url": url})[0]


class Command(BaseCommand):
    help = __doc__.split("\n\n")[0]
    replace = False  # a new deck version from its owner replaces the deck (content/decks.py)

    def add_arguments(self, parser):
        parser.add_argument("--exam", action="append", choices=list(sources.SOURCES),
                            help="exam family to import (repeatable; default: all)")
        parser.add_argument("--edition", type=parse_editions, action="append",
                            help="edition(s), e.g. 2026, 2002-2015 (default: all with exams/<edition>.json)")
        parser.add_argument("--skip-taxonomy", action="store_true")
        parser.add_argument("--dry-run", action="store_true", help="report what would change, save nothing")
        parser.add_argument("--data-dir", type=Path, default=settings.INGEST_DATA_DIR)
        parser.add_argument("--owner", help="username owning new editions (default: the exam's existing owner)")

    def handle(self, *args, exam, edition, skip_taxonomy, dry_run, data_dir, owner=None, **options):
        self.dry_run = dry_run
        self.owner = None
        if owner:
            try:
                self.owner = get_user_model().objects.get(username=owner, is_active=True)
            except get_user_model().DoesNotExist:
                raise CommandError(f"no active user {owner!r}") from None
        self.stats = Counter()
        wanted = {e for group in edition for e in group} if edition else None
        try:
            with transaction.atomic():
                if not skip_taxonomy:
                    self.import_taxonomy(data_dir / "taxonomy.yaml")
                for name in exam or sources.SOURCES:
                    source = sources.get(name)
                    self.import_exam(source, source.paths(data_dir), wanted)
                if dry_run:
                    raise DryRun
        except DryRun:
            self.stdout.write(self.style.WARNING("dry run: nothing was saved"))
        self.stdout.write(", ".join(f"{k}: {v}" for k, v in sorted(self.stats.items())) or "nothing to import")

    # --- taxonomy ------------------------------------------------------------------------------------
    def import_taxonomy(self, path: Path) -> None:
        try:
            tax = load_taxonomy(path)  # validates: ids, requires DAG, names in every language
        except (TaxonomyError, FileNotFoundError) as e:
            raise CommandError(str(e))
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        requires = {}
        position = 0
        for f in data["fields"]:
            field, _ = Field.objects.update_or_create(
                id=f["id"], defaults={"names": tax.fields[f["id"]], "exam_section": f.get("exam_section"),
                                      "position": position})
            position += 1
            for c in f["courses"]:
                course, _ = Course.objects.update_or_create(
                    id=c["id"], defaults={"field": field, "names": tax.courses[c["id"]][0], "note": c.get("note", ""),
                                          "position": position})
                position += 1
                for s in c["subjects"]:
                    subject = tax.subjects[s["id"]]
                    _, created = Subject.objects.update_or_create(
                        id=s["id"], defaults={"course": course, "names": subject.names, "position": position,
                                              "syllabus": {k: list(v) for k, v in subject.syllabus.items()},
                                              "also_in": s.get("also_in") or []})
                    self.stats["subjects created" if created else "subjects updated"] += 1
                    requires[s["id"]] = subject.requires
                    position += 1
        for sid, reqs in requires.items():
            Subject.objects.get(id=sid).requires.set(reqs)
        if gone := sorted(set(Subject.objects.values_list("id", flat=True)) - set(requires)):
            self.stdout.write(self.style.WARNING(f"subjects in the database but not in {path.name} (kept): {gone}"))

    # --- exams ---------------------------------------------------------------------------------------
    def import_exam(self, source, paths: Paths, wanted: set[str] | None) -> None:
        editions = [e for e in source.editions(paths) if paths.exam(e).is_file() and (wanted is None or e in wanted)]
        if not editions:
            return
        exam, _ = Exam.objects.update_or_create(
            slug=source.name, defaults={"title": source.title, "language": source.labeling.language,
                                        "item_type": source.item_type})
        if source.board and exam.board_id is None:  # a board set in the admin is kept
            exam.board = board(source.board)
            exam.save(update_fields=["board"])
        for name in editions:
            self.import_edition(exam, name, paths, source)

    def default_owner(self, exam: Exam):
        """Who owns a new edition: --owner, else the one owner of the exam's other editions. Flashcard decks
        are someone's product: never guessed (they're uploaded by their owner, or need --owner)."""
        if self.owner or exam.item_type != ItemType.QUESTION:
            return self.owner
        owners = set(exam.editions.values_list("owner", flat=True))
        if len(owners) == 1 and None not in owners:
            return get_user_model().objects.get(pk=owners.pop())
        return None

    def import_edition(self, exam: Exam, name: str, paths: Paths, source=None) -> None:
        data = read_json(paths.exam(name))
        meta = data["exam"]
        owner = self.default_owner(exam) if not exam.editions.filter(edition=name).exists() else None
        edition, created = ExamEdition.objects.get_or_create(
            exam=exam, edition=name,
            defaults={"license": License.from_rights((meta.get("rights") or {}).get("status")), "owner": owner})
        if created and owner:
            self.stdout.write(f"{exam.slug} {name}: owned by {owner}")
        own_board = source.board_for(name) if source else None
        if own_board and own_board != source.board and edition.board_id is None:  # a board set in the app is kept
            edition.board = board(own_board)
        for attr in ("year", "rights", "source", "n_questions", "n_alternatives", "sections", "parser_version",
                     "warnings"):
            setattr(edition, attr, meta.get(attr) if meta.get(attr) is not None else getattr(edition, attr))
        if meta.get("edition_title") and not edition.title:  # a title set in the app (admin, upload) is kept
            edition.title = meta["edition_title"]
        edition.save()
        self.stats["editions created" if created else "editions updated"] += 1

        existing = {q.uid: q for q in edition.questions.all()}
        seen = set()
        for q in data["questions"]:
            seen.add(q["uid"])
            question = existing.get(q["uid"])
            if question and question.locked and not self.replace:
                if question.removed:  # back in the file
                    Question.objects.filter(pk=question.pk).update(removed=False)
                self.stats["questions locked (kept)"] += 1
                continue
            values = {f: q.get(f) if q.get(f) is not None else Question._meta.get_field(f).get_default()
                      for f in QUESTION_FIELDS}
            values.update(removed=False, **({"locked": False} if self.replace else {}))
            question, created = Question.objects.update_or_create(uid=q["uid"], defaults={"edition": edition, **values})
            self.stats["questions created" if created else "questions updated"] += 1
            self.import_explanation(question, q.get("explanation"))
            self.import_figures(question, q.get("figures") or [], paths)
        if missing := sorted(set(existing) - seen):
            if self.replace:
                Question.objects.filter(edition=edition, uid__in=missing).update(removed=True)
                self.stats["questions removed (not in the new version)"] += len(missing)
            else:
                self.stdout.write(self.style.WARNING(f"{edition}: in the database but not in the file (kept): {missing}"))

        if paths.labels(name).is_file():
            self.import_labels(edition, read_json(paths.labels(name)))

    def import_explanation(self, question: Question, text: str | None) -> None:
        """The source's explanation (Anki: the card's justification) becomes the default one, unless someone
        saved a default explanation in the app (explanation_updated_by is set then) and this isn't a new version
        replacing the deck."""
        edited = question.explanation_updated_by_id is not None
        if not text or (edited and not self.replace) or (question.explanation == text and not edited):
            return
        question.explanation, question.explanation_updated_by, question.explanation_updated_at = text, None, None
        question.save(update_fields=["explanation", "explanation_updated_by", "explanation_updated_at"])
        self.stats["explanations imported"] += 1

    def import_figures(self, question: Question, figures: list[dict], paths: Paths) -> None:
        refs = []
        for position, fig in enumerate(figures):
            refs.append(fig["path"])
            src = paths.exam_dir / fig["path"]
            if not src.is_file():
                self.stdout.write(self.style.WARNING(f"{question.uid}: figure file not found: {src}"))
                continue
            content = src.read_bytes()
            figure, _ = Figure.objects.get_or_create(question=question, ref=fig["path"],
                                                     defaults={"caption": fig.get("caption", ""), "position": position})
            figure.caption, figure.position = fig.get("caption", ""), position
            figure.digest = hashlib.sha256(content).hexdigest()[:16]
            # always the same file name (no storage suffixes), so a fresh database reuses files already in MEDIA_ROOT
            name = figure_path(figure, src.name)
            storage = figure.file.storage
            if not (storage.exists(name) and self._same_content(storage, name, content)):
                if not self.dry_run:
                    if storage.exists(name):
                        storage.delete(name)
                    storage.save(name, ContentFile(content))
                self.stats["figure files copied"] += 1
            figure.file.name = name
            figure.save()
        question.figures.exclude(ref__in=refs).delete()

    @staticmethod
    def _same_content(storage, name: str, content: bytes) -> bool:
        with storage.open(name, "rb") as f:
            return hashlib.sha256(f.read()).digest() == hashlib.sha256(content).digest()

    # --- labels --------------------------------------------------------------------------------------
    def import_labels(self, edition: ExamEdition, data: dict) -> None:
        questions = {q.number: q for q in edition.questions.all()}
        subjects = set(Subject.objects.values_list("id", flat=True))
        for entry in data["labels"]:
            question = questions.get(entry["question"])
            if question is None:
                continue
            current = Label.objects.filter(question=question).first()
            if current and current.source == Label.Source.APP:
                self.stats["labels edited in the app (kept)"] += 1
                continue
            unknown = [s for s in [entry.get("subject"), *entry.get("secondary_subjects", [])] if s and s not in subjects]
            if unknown:
                self.stdout.write(self.style.WARNING(f"{question.uid}: unknown subject(s) {unknown}; label skipped"))
                self.stats["labels skipped"] += 1
                continue
            label, created = Label.objects.update_or_create(question=question, defaults={
                "subject_id": entry.get("subject"),
                "confidence": entry.get("confidence") or Label.Confidence.LOW,
                "labeled_by": entry.get("labeled_by") or "",
                "source": Label.Source.INGEST,
                "prompt_version": entry.get("prompt_version"),
                "taxonomy_version": data.get("taxonomy_version"),
                "note": entry.get("note") or "",
                "rationale": entry.get("rationale") or "",
                "gap": entry.get("gap") or "",
                "content_hash": entry.get("content_hash") or "",
            })
            label.secondary_subjects.set(entry.get("secondary_subjects", []))
            self.stats["labels created" if created else "labels updated"] += 1
