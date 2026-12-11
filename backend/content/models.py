"""Content shared by all users: the taxonomy, exams and their questions, figures and subject labels.

Loaded from the ingest pipeline's outputs by `manage.py import_ingest` (see ingest/model.py for the source
format). Per-user data (attempts, FSRS state, mastery) lives in other apps and points at Question/Subject.
"""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Exists, F, OuterRef, Q
from django.db.models.functions import Coalesce
from django.utils import timezone

from ingest.model import KINDS


class License(models.TextChoices):
    """Who may see a question and what it may be used for. When in doubt: PRIVATE."""
    PRIVATE = "private", "Private (owner only: copyrighted or rights unknown)"
    PUBLIC_DOMAIN = "public_domain", "Public domain / openly licensed"
    OWNED = "owned", "Owned (written by us; shareable, not cleared for sale)"
    SELLABLE = "sellable", "Sellable (owned and cleared for paid decks)"

    @classmethod
    def shareable(cls) -> list[str]:
        """May be shown to users other than the owner."""
        return [cls.PUBLIC_DOMAIN, cls.OWNED, cls.SELLABLE]

    @classmethod
    def for_paid_decks(cls) -> list[str]:
        """May be included in anything sold. Never PRIVATE (e.g. GRE practice books) or OWNED."""
        return [cls.PUBLIC_DOMAIN, cls.SELLABLE]

    @classmethod
    def from_rights(cls, status: str | None) -> str:
        """Ingest `rights.status` -> license. Anything unknown or missing is PRIVATE (fail closed)."""
        return cls.PUBLIC_DOMAIN if status == "redistributable" else cls.PRIVATE


def _names_help() -> str:
    return 'Names per language, e.g. {"en": "Linear Algebra", "pt": "Álgebra Linear"}'


class TaxonomyNode(models.Model):
    id = models.CharField(primary_key=True, max_length=100)
    names = models.JSONField(help_text=_names_help())
    position = models.PositiveIntegerField(default=0, help_text="Order in the taxonomy file (study order).")

    class Meta:
        abstract = True
        ordering = ["position"]

    def name(self, lang: str = "en") -> str:
        return self.names.get(lang) or self.names.get("en") or self.id

    def __str__(self) -> str:
        return f"{self.id} — {self.name()}"


class Field(TaxonomyNode):
    exam_section = models.PositiveSmallIntegerField(null=True, blank=True,
                                                    help_text="POSCOMP block where this field usually appears.")


class Course(TaxonomyNode):
    field = models.ForeignKey(Field, on_delete=models.PROTECT, related_name="courses")
    note = models.TextField(blank=True)


class Subject(TaxonomyNode):
    course = models.ForeignKey(Course, on_delete=models.PROTECT, related_name="subjects")
    syllabus = models.JSONField(default=dict, blank=True, help_text="Official syllabus phrases per exam.")
    also_in = models.JSONField(default=list, blank=True)
    requires = models.ManyToManyField("self", symmetrical=False, related_name="required_by", blank=True,
                                      help_text="Subjects to master before this one.")

    @property
    def field(self) -> Field:
        return self.course.field


class ExamBoard(models.Model):
    """Who writes and applies an exam (the "banca"): SBC, ETS, FGV, Cebraspe, ... Created by the importer from
    ingest/boards.py, or in the admin."""
    slug = models.SlugField(primary_key=True)
    name = models.CharField(max_length=100, help_text="Short name shown in the app: FGV, Cebraspe.")
    full_name = models.CharField(max_length=300, blank=True)
    url = models.URLField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class ItemType(models.TextChoices):
    """What an exam's items are, which decides how they're scheduled (study.services). Declared by the ingest
    source, never chosen by users."""
    QUESTION = "question", "Exam questions: scheduled per subject (learn the skill, not the answer)"
    FLASHCARD = "flashcard", "Flashcards: each card scheduled on its own (recall is the point)"


class Exam(models.Model):
    """An exam family: POSCOMP, GRE Mathematics, ... or a flashcard deck."""
    slug = models.SlugField(primary_key=True)
    title = models.CharField(max_length=200)
    language = models.CharField(max_length=10, help_text="Language of the questions, e.g. pt, en.")
    item_type = models.CharField(max_length=20, choices=ItemType.choices, default=ItemType.QUESTION,
                                 help_text="Set by the importer from the ingest source.")
    board = models.ForeignKey(ExamBoard, on_delete=models.PROTECT, null=True, blank=True, related_name="exams",
                              help_text="Who writes the exam; an edition may name another (the board changed).")

    def __str__(self) -> str:
        return self.title


class DeckStatus(models.TextChoices):
    """Draft: only its owner (and admins) see it, until it is first published; moved back to draft after that, it
    is being revised: its students keep it, marked as such (`ExamEdition.in_revision`). Published: students with
    access see it. Archived: retired by its owner; students who already have access keep it, nobody new gets it.
    Students are never cut off by what their teacher does with a deck; nothing is ever deleted."""
    DRAFT = "draft", "Draft"
    PUBLISHED = "published", "Published"
    ARCHIVED = "archived", "Archived"

    @classmethod
    def visible(cls) -> list[str]:
        """Statuses in which students with access see a deck (and a draft once published: `open_to_students`)."""
        return [cls.PUBLISHED, cls.ARCHIVED]


def open_to_students(prefix: str = "") -> Q:
    """The decks students with access see: published or archived, or moved back to draft after being published."""
    return Q(**{f"{prefix}status__in": DeckStatus.visible()}) | Q(**{f"{prefix}published_at__isnull": False})


class ExamEdition(models.Model):
    """One sitting of an exam (a POSCOMP year, a GRE practice form) or one flashcard deck: the unit that is
    owned, and that students are given access to (AccessGrant)."""
    exam = models.ForeignKey(Exam, on_delete=models.PROTECT, related_name="editions")
    edition = models.CharField(max_length=50)
    title = models.CharField(max_length=200, blank=True, help_text="Display name, e.g. a deck's \"Criminologia\".")
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
                              related_name="decks", help_text="The content owner; empty = the platform (admins).")
    brand = models.ForeignKey("brands.Brand", on_delete=models.SET_NULL, null=True, blank=True, related_name="decks",
                              help_text="Listed on this brand's host. Filled from the owner's brand when they have "
                                        "exactly one; empty: listed on the platform's own host only. Not an access "
                                        "rule: AccessGrant decides who sees the deck.")
    status = models.CharField(max_length=20, choices=DeckStatus.choices, default=DeckStatus.PUBLISHED)
    board = models.ForeignKey(ExamBoard, on_delete=models.PROTECT, null=True, blank=True, related_name="editions",
                              help_text="Only when it differs from the exam's board (e.g. a new board this year).")
    year = models.PositiveSmallIntegerField(null=True, blank=True)
    license = models.CharField(max_length=20, choices=License.choices, default=License.PRIVATE,
                               help_text="Default for its questions. Set from the ingest rights on first import; "
                                         "kept on re-imports, so changes made here stick.")
    rights = models.JSONField(default=dict, blank=True,
                              help_text="Copyright metadata from ingest: status, holder, basis, notice, url.")
    source = models.CharField(max_length=300, blank=True)
    n_questions = models.PositiveSmallIntegerField(default=0)
    n_alternatives = models.PositiveSmallIntegerField(default=0)
    sections = models.JSONField(default=dict, blank=True)
    parser_version = models.PositiveSmallIntegerField(null=True, blank=True)
    warnings = models.JSONField(default=list, blank=True)
    imported_at = models.DateTimeField(auto_now=True)
    published_at = models.DateTimeField(null=True, blank=True, editable=False,
                                        help_text="First published. Moved back to draft after that, the deck stays "
                                                  "open to its students, marked as being revised.")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["exam", "edition"], name="unique_exam_edition")]
        ordering = ["exam", "edition"]
        verbose_name = "deck"  # "Decks" in the admin, as everywhere else in the app (the teacher's area, grants)

    def __str__(self) -> str:
        return self.title or f"{self.exam.title} {self.edition}"

    def save(self, *args, **kwargs):
        if self.brand_id is None and self.owner_id is not None and self._state.adding:
            from brands.models import Brand
            self.brand = Brand.only_one_of(self.owner_id)
        if self.status != DeckStatus.DRAFT and self.published_at is None:
            self.published_at = timezone.now()
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = {*kwargs["update_fields"], "published_at"}
        super().save(*args, **kwargs)

    @property
    def in_revision(self) -> bool:
        """Moved back to draft after being published: its students still see it, marked as being revised."""
        return self.status == DeckStatus.DRAFT and self.published_at is not None

    @property
    def effective_board(self) -> "ExamBoard | None":
        """The edition's own board, else its exam's."""
        return self.board or self.exam.board


class QuestionQuerySet(models.QuerySet):
    def with_effective_license(self):
        """Annotates `resolved_license`: the question's own license, else its edition's. (Not named
        `effective_license`, which is the per-instance property and can't be overwritten by an annotation.)"""
        return self.annotate(resolved_license=Coalesce(F("license"), F("edition__license")))

    def shareable(self):
        """Questions other users may see."""
        return self.with_effective_license().filter(resolved_license__in=License.shareable())

    def for_paid_decks(self):
        """The only entry point for anything that is sold."""
        return self.with_effective_license().filter(resolved_license__in=License.for_paid_decks())

    def visible_to(self, user):
        """The only way to choose which questions a user may see (API, media files, sessions). Fails closed:
        - admins: everything;
        - a deck's owner: their whole deck, whatever its license or status;
        - anyone else: decks they have an active AccessGrant for, either to the deck itself or to its owner's
          catalog (every deck the teacher owns, at any level), unless the deck is a draft never published
          (`open_to_students`), and only questions whose license may be shown to others (a grant never unlocks
          PRIVATE content), except a *testing* grant: given by an admin to a test account, it shows the whole deck
          whatever its license. Testing grants count outside production only (settings.TESTING_GRANTS).
          Through a catalog, an archived deck stays only for those who answered one of its cards: nobody who
          studied it is cut off, and new subscribers don't get a deck its teacher retired.
        Cards a deck's latest version dropped (`removed`) are seen by nobody; their history is kept."""
        from study.models import Attempt  # study depends on content: imported here

        if not (user and user.is_authenticated and user.is_active):
            return self.none()
        if user.is_superuser:
            return self.filter(removed=False)
        granted = AccessGrant.objects.active().filter(user=user, edition=OuterRef("edition"))
        subscribed = AccessGrant.objects.active().filter(user=user, teacher=OuterRef("edition__owner"))
        studied = Attempt.objects.filter(user=user, question__edition=OuterRef("edition"))
        catalog = Q(Exists(subscribed)) & (~Q(edition__status=DeckStatus.ARCHIVED) | Q(Exists(studied)))
        rule = (Q(edition__owner=user)
                | ((Q(Exists(granted)) | catalog)
                   & Q(open_to_students("edition__"), resolved_license__in=License.shareable())))
        if settings.TESTING_GRANTS:
            testing = granted.filter(source=AccessGrant.Source.TESTING)
            rule |= Q(Exists(testing), open_to_students("edition__"))
        return self.with_effective_license().filter(rule, removed=False)

    def in_brand(self, brand_id):
        """The catalog of a brand's host: its decks only. None (the platform's own host): no filter. Not an access
        rule (that is `visible_to`): it only decides what the host lists."""
        return self if brand_id is None else self.filter(edition__brand_id=brand_id)


class Question(models.Model):
    uid = models.CharField(max_length=100, unique=True, help_text="exam-edition-number, from ingest.")
    edition = models.ForeignKey(ExamEdition, on_delete=models.CASCADE, related_name="questions")
    number = models.PositiveSmallIntegerField()
    kind = models.CharField(max_length=30, choices=[(k, k) for k in KINDS], default="single_choice")
    group = models.CharField(max_length=100, blank=True, default="",
                             help_text="Questions sharing a passage share a group id.")
    exam_section = models.PositiveSmallIntegerField(null=True, blank=True)
    stem = models.TextField(help_text="Markdown with LaTeX; figures referenced by their ingest path.")
    alternatives = models.JSONField(default=list, blank=True, help_text='[{"letter": "A", "text": "..."}]')
    items = models.JSONField(default=list, blank=True)
    answer = models.JSONField(null=True, blank=True, help_text="Shape depends on kind; null when annulled.")
    annulled = models.BooleanField(default=False)
    source_field = models.CharField(max_length=200, blank=True, default="")
    stats = models.JSONField(null=True, blank=True, help_text='e.g. {"p_correct": 84}')
    answers_by_key = models.JSONField(null=True, blank=True)
    content_hash = models.CharField(max_length=64, blank=True)
    warnings = models.JSONField(default=list, blank=True)
    license = models.CharField(max_length=20, choices=License.choices, null=True, blank=True,
                               help_text="Overrides the edition's license for this question.")
    locked = models.BooleanField(default=False, help_text="Edited here; re-imports leave its content alone (a new "
                                                          "version uploaded by the deck's owner replaces it).")
    removed = models.BooleanField(default=False, help_text="Not in its deck's latest version: nobody sees it, its "
                                                           "history is kept; back if a later version has it again.")
    answer_changed_at = models.DateTimeField(null=True, blank=True,
                                             help_text="When a new version of its deck changed its answer: students' "
                                                       "reviews of it started over then.")
    explanation = models.TextField(
        blank=True, default="", help_text="Default explanation of how to solve it (Markdown + LaTeX), written by the "
                                          "question's owner. Users may override it with their own (QuestionRecord).")
    explanation_updated_at = models.DateTimeField(null=True, blank=True)
    explanation_updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                               blank=True, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    objects = QuestionQuerySet.as_manager()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["edition", "number"], name="unique_edition_number")]
        ordering = ["edition", "number"]

    def __str__(self) -> str:
        return self.uid

    @property
    def is_flashcard(self) -> bool:
        return self.edition.exam.item_type == ItemType.FLASHCARD

    @property
    def effective_license(self) -> str:
        return self.license or self.edition.license

    def can_edit_explanation(self, user) -> bool:
        """Who may edit the default explanation: the deck's owner, or an admin."""
        if not (user and user.is_authenticated and user.is_active):
            return False
        return user.is_superuser or (self.edition.owner_id is not None and self.edition.owner_id == user.pk)

    def can_edit_content(self, user) -> bool:
        """Who may edit the question itself (statement, alternatives, answer key) in the app: the same people as
        its default explanation, i.e. the deck's owner or an admin."""
        return self.can_edit_explanation(user)


class AccessGrantQuerySet(models.QuerySet):
    def active(self, now=None):
        now = now or timezone.now()
        return self.filter(revoked_at__isnull=True).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))


class AccessGrant(models.Model):
    """A student's access, to one of two things (exactly one, a database constraint):
    - a teacher's catalog at a level (a subscription): every deck the teacher owns, decks published later
      included; level 2 adds the teacher's materials (materials/) and level 3 their study schedules (to come). Payments
      create these, and teachers and admins give them by hand;
    - one deck, flashcards only (level 1): testing access, a gift.
    Given by an admin or by the teacher (owners can't revoke: only admins can); later, by payments (`expires_at`
    at the end of the period). An upgrade is a new grant at the higher level: the highest active one counts.
    Never deleted, so the history stays."""

    class Source(models.TextChoices):
        MANUAL = "manual", "Given by hand"
        TESTING = "testing", "Testing (admins only: also shows private content)"

    class Level(models.IntegerChoices):
        FLASHCARDS = 1, "Flashcards"
        MATERIALS = 2, "Flashcards and materials"
        SCHEDULES = 3, "Flashcards, materials and schedules"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="access_grants")
    edition = models.ForeignKey(ExamEdition, on_delete=models.PROTECT, null=True, blank=True, related_name="grants",
                                verbose_name="deck", help_text="One deck (flashcards only); empty for a catalog.")
    teacher = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
                                related_name="catalog_grants",
                                help_text="A subscription to this teacher's catalog (every deck they own); empty for "
                                          "one deck.")
    level = models.PositiveSmallIntegerField(choices=Level.choices, default=Level.FLASHCARDS,
                                             help_text="What a catalog grant opens; a deck's grant is flashcards only.")
    source = models.CharField(max_length=20, choices=Source.choices, default=Source.MANUAL)
    granted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True, help_text="Empty: doesn't expire.")
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+")

    objects = AccessGrantQuerySet.as_manager()

    class Meta:
        indexes = [models.Index(fields=["user", "edition"]), models.Index(fields=["user", "teacher"])]
        constraints = [
            models.CheckConstraint(
                condition=Q(edition__isnull=False, teacher__isnull=True, level=1)
                | Q(edition__isnull=True, teacher__isnull=False),
                name="grant_deck_or_catalog",
                violation_error_message="Give either one deck (flashcards only) or a teacher's catalog at a level."),
            models.CheckConstraint(
                condition=~Q(source="testing") | Q(edition__isnull=False), name="testing_grant_per_deck",
                violation_error_message="Testing access is given per deck."),
        ]

    def __str__(self) -> str:
        if self.edition_id:
            return f"{self.user} → {self.edition}"
        return f"{self.user} → {self.teacher}'s catalog ({self.get_level_display().lower()})"

    @property
    def target(self) -> str:
        """What it opens, for messages and security events."""
        return str(self.edition) if self.edition_id else f"{self.teacher}'s catalog"

    def clean(self):
        super().clean()
        if self.teacher_id and not self.teacher.is_owner:
            raise ValidationError({"teacher": "Only a content owner has a catalog."})

    @property
    def is_active(self) -> bool:
        return self.revoked_at is None and (self.expires_at is None or self.expires_at > timezone.now())


    def save(self, *args, **kwargs):
        # a testing grant opens private content: only admins (or the command line, granted_by empty) give one,
        # and never in production
        if self.source == self.Source.TESTING:
            if not settings.TESTING_GRANTS:
                raise PermissionError("testing access doesn't exist in production")
            if self.granted_by is not None and not self.granted_by.is_superuser:
                raise PermissionError("only admins can give testing access")
        super().save(*args, **kwargs)


def figure_path(figure: "Figure", filename: str) -> str:
    edition = figure.question.edition
    return f"questions/{edition.exam_id}/{edition.edition}/{filename}"


class DeckVersion(models.Model):
    """One upload of a deck's Anki package: the deck's history (content/decks.py). A pending version is a preview
    of what the upload would change, waiting for the deck's owner to apply or cancel it; an applied one is
    numbered and kept with its package, which its owner can download."""

    class Status(models.TextChoices):
        PENDING = "pending", "Preview, not applied"
        APPLIED = "applied", "Applied"

    edition = models.ForeignKey(ExamEdition, on_delete=models.CASCADE, related_name="versions", verbose_name="deck")
    number = models.PositiveSmallIntegerField(null=True, blank=True, help_text="1, 2, …; given when applied.")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="+")
    uploaded_at = models.DateTimeField(default=timezone.now)
    applied_at = models.DateTimeField(null=True, blank=True)
    based_on = models.PositiveSmallIntegerField(null=True, blank=True,
                                                help_text="The deck's latest version when previewed: applying "
                                                          "is refused if another one came in between.")
    package = models.CharField(max_length=300, blank=True,
                               help_text="The .apkg, relative to INGEST_DATA_DIR; empty for versions from before "
                                         "the history was kept.")
    changes = models.JSONField(default=dict, blank=True,
                               help_text='{"counts": {unchanged, updated, answer_changed, new, removed}, '
                                         '"cards": {category: [{number, uid, excerpt}]}, "overwritten_edits": n}')

    class Meta:
        ordering = ["-uploaded_at"]
        constraints = [models.UniqueConstraint(fields=["edition", "number"], name="unique_deck_version_number")]

    def __str__(self) -> str:
        return f"{self.edition} v{self.number or '?'}"



class Figure(models.Model):
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="figures")
    ref = models.CharField(max_length=300, help_text="Path as written in the markdown, e.g. media/2026/x.png.")
    file = models.FileField(upload_to=figure_path)
    caption = models.CharField(max_length=300, blank=True)
    position = models.PositiveSmallIntegerField(default=0)
    digest = models.CharField(max_length=16, blank=True, help_text="Start of the file's SHA-256, set on import.")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["question", "ref"], name="unique_question_figure")]
        ordering = ["question", "position"]

    @property
    def url(self) -> str:
        """The file's URL with its content digest: a figure fixed and re-imported keeps its file name, and
        browsers cache figures (see content/views.py), so a new digest makes them fetch the new picture."""
        return f"{self.file.url}?v={self.digest}" if self.digest else self.file.url


class Label(models.Model):
    """The subject a question tests. Field and course derive from the subject."""

    class Confidence(models.TextChoices):
        HIGH = "high"
        MEDIUM = "medium"
        LOW = "low"

    class Source(models.TextChoices):
        INGEST = "ingest", "Imported from the ingest pipeline"
        APP = "app", "Edited in the app (never overwritten by imports)"

    question = models.OneToOneField(Question, on_delete=models.CASCADE, related_name="label")
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT, null=True, blank=True, related_name="labels")
    secondary_subjects = models.ManyToManyField(Subject, blank=True, related_name="secondary_labels")
    confidence = models.CharField(max_length=10, choices=Confidence.choices, default=Confidence.LOW)
    labeled_by = models.CharField(max_length=100, help_text='"model:<id>", "human", "claude-code"')
    source = models.CharField(max_length=10, choices=Source.choices, default=Source.INGEST)
    prompt_version = models.PositiveSmallIntegerField(null=True, blank=True)
    taxonomy_version = models.PositiveSmallIntegerField(null=True, blank=True)
    note = models.TextField(blank=True, default="")
    rationale = models.TextField(blank=True, default="")
    gap = models.TextField(blank=True, default="")
    content_hash = models.CharField(max_length=64, blank=True, help_text="Question content when labeled.")
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"{self.question_id}: {self.subject_id}"

    @property
    def is_stale(self) -> bool:
        """The question changed after it was labeled."""
        return bool(self.content_hash) and self.content_hash != self.question.content_hash
