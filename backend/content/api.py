"""Content endpoints: taxonomy, exams, question lists and question details.

Everything goes through `Question.objects.visible_to(user)`, so licensing decides what each user sees: a
question the user may not see is a 404, and counts only include visible questions. The correct answer is
never part of these payloads; it comes back in the response to an attempt (study/api.py).
"""
from collections import Counter

from datetime import datetime

from django.db.models import OuterRef, Subquery
from django.utils import timezone
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _
from ninja import Field as SchemaField
from ninja import Query, Router, Schema, Status
from ninja.pagination import PageNumberPagination, paginate

from brands.hosts import brand_id
from content.models import Exam, Field, ItemType, Question
from content.queries import filter_questions
from ingest.sources.anki_cards.apkg import STYLE_TAGS
from study.models import QuestionRecord

router = Router(tags=["content"])

Names = dict[str, str]


# --- taxonomy ------------------------------------------------------------------------------------------
class SubjectNode(Schema):
    id: str
    names: Names
    question_count: int


class CourseNode(Schema):
    id: str
    names: Names
    subjects: list[SubjectNode]


class FieldNode(Schema):
    id: str
    names: Names
    courses: list[CourseNode]


@router.get("/taxonomy", response=list[FieldNode])
def taxonomy(request, type: ItemType | None = None, exam: str | None = None, edition: str | None = None):
    """The whole taxonomy with the number of questions the user can see per subject: of one item type (the
    Exams section counts exam questions only) and of one exam or edition (a flashcard deck's subjects)."""
    visible = filter_questions(Question.objects.visible_to(request.user).in_brand(brand_id(request))
                               .filter(label__subject__isnull=False),
                               request.user, {"type": type, "exam": exam, "edition": edition})
    counts = Counter(visible.values_list("label__subject", flat=True))
    fields = Field.objects.prefetch_related("courses__subjects").order_by("position")
    return [{"id": f.id, "names": f.names, "courses": [
        {"id": c.id, "names": c.names, "subjects": [
            {"id": s.id, "names": s.names, "question_count": counts.get(s.id, 0)}
            for s in sorted(c.subjects.all(), key=lambda s: s.position)]}
        for c in sorted(f.courses.all(), key=lambda c: c.position)]} for f in fields]


# --- exams ---------------------------------------------------------------------------------------------
class BoardOut(Schema):
    slug: str
    name: str = SchemaField(description="Short name: SBC, ETS, FGV, Cebraspe")
    full_name: str


class EditionOut(Schema):
    edition: str
    title: str = SchemaField(description="Display name (decks); empty for exam editions")
    year: int | None
    board: BoardOut | None = SchemaField(description="Who wrote this edition (its own board, else the exam's)")
    question_count: int


class ExamOut(Schema):
    slug: str
    title: str
    language: str
    item_type: ItemType = SchemaField(description="question (the Exams section) | flashcard (the Flashcards section)")
    board: BoardOut | None = SchemaField(description="Who writes the exam (an edition may name another)")
    editions: list[EditionOut]


@router.get("/exams", response=list[ExamOut])
def exams(request):
    """Exams and editions with at least one question the user can see (on a brand's host: its decks)."""
    counts = Counter(Question.objects.visible_to(request.user).in_brand(brand_id(request))
                     .values_list("edition__exam", "edition__edition"))
    out = []
    for exam in Exam.objects.select_related("board").prefetch_related("editions__board").order_by("slug"):
        editions = [{"edition": e.edition, "title": e.title, "year": e.year, "board": e.board or exam.board,
                     "question_count": counts[(exam.slug, e.edition)]}
                    for e in exam.editions.order_by("-year", "-edition") if counts[(exam.slug, e.edition)]]
        if editions:
            out.append({"slug": exam.slug, "title": exam.title, "language": exam.language,
                        "item_type": exam.item_type, "board": exam.board, "editions": editions})
    return out


# --- questions -----------------------------------------------------------------------------------------
class QuestionFilters(Schema):
    type: ItemType | None = SchemaField(None, description="question | flashcard")
    board: str | None = SchemaField(None, description="Exam board slug (sbc, ets, fgv, ...)")
    exam: str | None = None
    edition: str | None = None
    field: str | None = None
    course: str | None = None
    subject: str | None = None
    status: str | None = SchemaField(None, description="unseen | seen | wrong (last attempt wrong) | flagged")
    q: str | None = SchemaField(None, description="Text search in the statement")


class RecordOut(Schema):
    times_seen: int = SchemaField(description="0 when the record exists only for the repeat queue / own explanation")
    times_correct: int
    last_correct: bool | None
    flagged: bool
    repeat: bool = SchemaField(description="In the user's repeat queue")

    @staticmethod
    def resolve_repeat(obj):
        return obj.repeat_requested_at is not None


class QuestionSummary(Schema):
    """Built from the annotated queryset of `_visible_questions`; only the requested page is loaded."""
    uid: str
    exam: str
    exam_title: str
    edition: str
    edition_title: str = SchemaField(description="The deck's title (empty for exam editions)")
    number: int
    kind: str
    subject_id: str | None
    excerpt: str
    has_figures: bool
    annulled: bool
    times_seen: int
    last_correct: bool | None

    @staticmethod
    def resolve_exam(obj):
        return obj.edition.exam_id

    @staticmethod
    def resolve_exam_title(obj):
        return obj.edition.exam.title

    @staticmethod
    def resolve_edition(obj):
        return obj.edition.edition

    @staticmethod
    def resolve_edition_title(obj):
        return obj.edition.title

    @staticmethod
    def resolve_subject_id(obj):
        return getattr(getattr(obj, "label", None), "subject_id", None)

    @staticmethod
    def resolve_excerpt(obj):
        return _excerpt(obj.stem)

    @staticmethod
    def resolve_has_figures(obj):
        return bool(obj.figures.all())

    @staticmethod
    def resolve_times_seen(obj):
        return obj.my_times_seen or 0

    @staticmethod
    def resolve_last_correct(obj):
        return obj.my_last_correct


def _visible_questions(request):
    user_records = QuestionRecord.objects.filter(user=request.user, question=OuterRef("pk"))
    return (Question.objects.visible_to(request.user).in_brand(brand_id(request))
            .select_related("edition__exam", "label")
            .annotate(my_times_seen=Subquery(user_records.values("times_seen")[:1]),
                      my_last_correct=Subquery(user_records.values("last_correct")[:1])))


def _excerpt(markdown: str, length: int = 180) -> str:
    """The start of a question as one line, without images and colors (cutting could split a color's tags)."""
    markdown = STYLE_TAGS.sub("", markdown)
    text = " ".join(line for line in markdown.split("\n") if not line.strip().startswith("!["))
    text = " ".join(text.split())
    return text if len(text) <= length else text[:length].rsplit(" ", 1)[0] + " …"


@router.get("/questions", response=list[QuestionSummary])
@paginate(PageNumberPagination, page_size=20)
def questions(request, filters: Query[QuestionFilters]):
    qs = filter_questions(_visible_questions(request), request.user, filters.dict())
    return qs.order_by("edition__exam_id", "-edition__year", "edition__edition", "number").prefetch_related("figures")


class Alternative(Schema):
    letter: str
    text: str


class Item(Schema):
    label: str
    text: str


class SubjectRef(Schema):
    id: str
    names: Names
    course_id: str
    course_names: Names
    field_id: str


class QuestionDetail(Schema):
    uid: str
    exam: str
    exam_title: str
    language: str
    edition: str
    edition_title: str = SchemaField(description="The deck's title (empty for exam editions)")
    board: BoardOut | None = SchemaField(description="Who wrote it (the edition's board, else the exam's)")
    number: int
    kind: str
    group: str
    exam_section: int | None
    stem: str = SchemaField(description="Markdown with LaTeX; figure links point to /media/... URLs")
    alternatives: list[Alternative]
    items: list[Item]
    annulled: bool
    deck_in_revision: bool = SchemaField(description="Its deck was moved back to draft by its teacher to revise it")
    answer_changed_at: datetime | None = SchemaField(description="When a new version of its deck changed its answer "
                                                                 "(reviews of it started over)")
    stats: dict | None
    subject: SubjectRef | None
    secondary_subjects: list[SubjectRef]
    record: RecordOut | None
    flashcard: bool = SchemaField(description="A flashcard (scheduled on its own) rather than an exam question "
                                              "(scheduled through its subject)")
    has_explanation: bool = SchemaField(description="A default explanation exists (fetch it from .../explanation)")
    has_my_explanation: bool = SchemaField(description="The user wrote their own explanation")
    can_edit: bool = SchemaField(description="The user may edit the question itself (owner or admin: .../content)")
    previous_uid: str | None = SchemaField(description="Previous visible question of the same edition")
    next_uid: str | None


def _subject_ref(subject) -> dict:
    course = subject.course
    return {"id": subject.id, "names": subject.names, "course_id": course.id, "course_names": course.names,
            "field_id": course.field_id}


def link_figures(question: Question, text: str) -> str:
    """Point figure links in the markdown at the stored files."""
    for fig in question.figures.all():
        text = text.replace(f"]({fig.ref})", f"]({fig.url})")
    return text


@router.get("/questions/{uid}", response=QuestionDetail)
def question_detail(request, uid: str):
    visible = Question.objects.visible_to(request.user)
    q = get_object_or_404(visible.select_related("edition__exam__board", "edition__board").prefetch_related(
        "figures", "label__subject__course", "label__secondary_subjects__course"), uid=uid)
    label = getattr(q, "label", None)
    record = QuestionRecord.objects.filter(user=request.user, question=q).first()
    siblings = visible.filter(edition=q.edition)
    previous = siblings.filter(number__lt=q.number).order_by("-number").values_list("uid", flat=True).first()
    following = siblings.filter(number__gt=q.number).order_by("number").values_list("uid", flat=True).first()
    return {
        "uid": q.uid, "exam": q.edition.exam_id, "exam_title": q.edition.exam.title,
        "language": q.edition.exam.language, "edition": q.edition.edition, "edition_title": q.edition.title,
        "board": q.edition.effective_board, "number": q.number, "kind": q.kind,
        "group": q.group, "exam_section": q.exam_section, "stem": link_figures(q, q.stem),
        "alternatives": [{"letter": a["letter"], "text": link_figures(q, a["text"])} for a in q.alternatives],
        "items": [{"label": i["label"], "text": link_figures(q, i["text"])} for i in q.items],
        "annulled": q.annulled, "deck_in_revision": q.edition.in_revision,
        "answer_changed_at": q.answer_changed_at, "stats": q.stats,
        "subject": _subject_ref(label.subject) if label and label.subject else None,
        "secondary_subjects": [_subject_ref(s) for s in label.secondary_subjects.all()] if label else [],
        "record": record, "flashcard": q.is_flashcard, "has_explanation": bool(q.explanation.strip()),
        "has_my_explanation": bool(record and record.explanation.strip()),
        "can_edit": q.can_edit_content(request.user),
        "previous_uid": previous, "next_uid": following,
    }


# --- explanations --------------------------------------------------------------------------------------
class ExplanationOut(Schema):
    """Fetched on demand (the user chooses to see it), never part of the question payload."""
    default: str = SchemaField(description="The question's explanation, by its owner (Markdown + LaTeX)")
    default_updated_at: datetime | None
    mine: str | None = SchemaField(description="The user's own explanation, shown instead of the default")
    mine_updated_at: datetime | None
    can_edit_default: bool


class ExplanationIn(Schema):
    text: str = SchemaField(max_length=20_000, description="Markdown + LaTeX; empty to clear")


def explanation_out(question: Question, user) -> dict:
    record = QuestionRecord.objects.filter(user=user, question=question).first()
    mine = record.explanation if record and record.explanation.strip() else None
    return {"default": link_figures(question, question.explanation),  # imported ones may show figures
            "default_updated_at": question.explanation_updated_at,
            "mine": mine, "mine_updated_at": record.explanation_updated_at if mine else None,
            "can_edit_default": question.can_edit_explanation(user)}


@router.get("/questions/{uid}/explanation", response=ExplanationOut)
def explanation(request, uid: str):
    question = get_object_or_404(Question.objects.visible_to(request.user), uid=uid)
    return explanation_out(question, request.user)


class Error(Schema):
    detail: str


@router.put("/questions/{uid}/explanation", response={200: ExplanationOut, 403: Error, 404: Error})
def save_default_explanation(request, uid: str, data: ExplanationIn):
    """The default explanation, shown to everyone without their own. Only the question's owner may edit it."""
    question = get_object_or_404(Question.objects.visible_to(request.user), uid=uid)
    if not question.can_edit_explanation(request.user):
        return Status(403, {"detail": _("Only the question's owner can edit its default explanation.")})
    question.explanation = data.text.strip()
    question.explanation_updated_at, question.explanation_updated_by = timezone.now(), request.user
    question.save(update_fields=["explanation", "explanation_updated_at", "explanation_updated_by"])
    return Status(200, explanation_out(question, request.user))


# --- editing a question (deck owner, admins) ------------------------------------------------------------
Answer = str | int | float | list[str] | list[bool] | None


class FigureRef(Schema):
    ref: str = SchemaField(description="As written in the markdown, e.g. media/2026/x.png")
    url: str


class ContentOut(Schema):
    """The question as stored, for editing: figure links keep their ingest paths (`figures` maps them to URLs),
    and the answer key is included, so only those who may edit it (deck owner, admins) get it."""
    kind: str
    stem: str
    alternatives: list[Alternative]
    items: list[Item]
    answer: Answer = SchemaField(description="Shape depends on kind (see ingest/model.py KINDS)")
    annulled: bool
    locked: bool = SchemaField(description="Edited here; re-imports leave it alone")
    figures: list[FigureRef]


class AlternativeIn(Schema):
    letter: str = SchemaField(max_length=5)
    text: str = SchemaField(max_length=10_000)


class ItemIn(Schema):
    label: str = SchemaField(max_length=20)
    text: str = SchemaField(max_length=10_000)


class ContentIn(Schema):
    """Text edits: the alternatives and items keep their letters and labels (the admin site changes structure)."""
    stem: str = SchemaField(max_length=50_000)
    alternatives: list[AlternativeIn] = SchemaField(max_length=26)
    items: list[ItemIn] = SchemaField(max_length=50)
    answer: Answer
    annulled: bool


def content_out(question: Question) -> dict:
    return {"kind": question.kind, "stem": question.stem, "alternatives": question.alternatives,
            "items": question.items, "answer": question.answer, "annulled": question.annulled,
            "locked": question.locked,
            "figures": [{"ref": f.ref, "url": f.url} for f in question.figures.all()]}


def _number(value) -> bool:
    if isinstance(value, bool):
        return False
    try:
        float(value)
        return True
    except (TypeError, ValueError):
        return False


def answer_problem(question: Question, answer, annulled: bool) -> str | None:
    """Why the answer doesn't fit the question's kind, or None."""
    letters = [a["letter"] for a in question.alternatives]
    one_of = {"letters": ", ".join(letters)}
    if answer is None:
        if annulled or question.kind == "open":
            return None
        return _("Choose the correct answer, or mark the question as annulled.")
    match question.kind:
        case "single_choice":
            if not (isinstance(answer, str) and answer in letters):
                return _("The answer must be one of %(letters)s.") % one_of
        case "multiple_select":
            if not (isinstance(answer, list) and answer and all(isinstance(a, str) and a in letters for a in answer)
                    and len(set(answer)) == len(answer)):
                return _("The answer must be one or more of %(letters)s.") % one_of
        case "true_false_items":
            if not (isinstance(answer, list) and len(answer) == len(question.items)
                    and all(isinstance(a, bool) for a in answer)):
                return _("Mark each item as true or false.")
        case "numeric":
            if not _number(answer):
                return _("The answer must be a number.")
        case "open":
            if not isinstance(answer, str):
                return _("The reference answer must be text.")
    return None


def content_problem(question: Question, data: ContentIn) -> str | None:
    letters = [a["letter"] for a in question.alternatives]
    if [a.letter for a in data.alternatives] != letters:
        return _("The alternatives must stay %(letters)s, in this order.") % {"letters": ", ".join(letters) or "–"}
    labels = [i["label"] for i in question.items]
    if [i.label for i in data.items] != labels:
        return _("The items must stay %(labels)s, in this order.") % {"labels": ", ".join(labels) or "–"}
    if not data.stem.strip():
        return _("The statement can't be empty.")
    if any(not a.text.strip() for a in data.alternatives) or any(not i.text.strip() for i in data.items):
        return _("An alternative or item can't be empty.")
    return answer_problem(question, data.answer, data.annulled)


@router.get("/questions/{uid}/content", response={200: ContentOut, 403: Error, 404: Error})
def question_content(request, uid: str):
    question = get_object_or_404(Question.objects.visible_to(request.user).prefetch_related("figures"), uid=uid)
    if not question.can_edit_content(request.user):
        return Status(403, {"detail": _("Only the deck's owner or an admin can edit this question.")})
    return Status(200, content_out(question))


@router.put("/questions/{uid}/content", response={200: ContentOut, 403: Error, 404: Error, 422: Error})
def save_question_content(request, uid: str, data: ContentIn):
    """Fix a question's text, answer key or annulment. The question becomes `locked`, so re-imports keep it."""
    question = get_object_or_404(Question.objects.visible_to(request.user).prefetch_related("figures"), uid=uid)
    if not question.can_edit_content(request.user):
        return Status(403, {"detail": _("Only the deck's owner or an admin can edit this question.")})
    if problem := content_problem(question, data):
        return Status(422, {"detail": problem})
    answer = data.answer
    if isinstance(answer, str) and question.kind != "open":
        answer = answer.strip()
    values = {
        "stem": data.stem.strip(),
        "alternatives": [{**old, "text": new.text.strip()} for old, new in zip(question.alternatives, data.alternatives)],
        "items": [{**old, "text": new.text.strip()} for old, new in zip(question.items, data.items)],
        "answer": answer, "annulled": data.annulled,
    }
    if any(getattr(question, f) != v for f, v in values.items()):
        for f, v in values.items():
            setattr(question, f, v)
        question.locked = True
        question.save(update_fields=[*values, "locked", "updated_at"])
    return Status(200, content_out(question))
