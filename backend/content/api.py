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

from content.models import Exam, Field, ItemType, Question
from content.queries import filter_questions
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
    visible = filter_questions(Question.objects.visible_to(request.user).filter(label__subject__isnull=False),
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
    """Exams and editions with at least one question the user can see."""
    counts = Counter(Question.objects.visible_to(request.user).values_list("edition__exam", "edition__edition"))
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
    return (Question.objects.visible_to(request.user)
            .select_related("edition__exam", "label")
            .annotate(my_times_seen=Subquery(user_records.values("times_seen")[:1]),
                      my_last_correct=Subquery(user_records.values("last_correct")[:1])))


def _excerpt(markdown: str, length: int = 180) -> str:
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
    stats: dict | None
    subject: SubjectRef | None
    secondary_subjects: list[SubjectRef]
    record: RecordOut | None
    flashcard: bool = SchemaField(description="A flashcard (scheduled on its own) rather than an exam question "
                                              "(scheduled through its subject)")
    has_explanation: bool = SchemaField(description="A default explanation exists (fetch it from .../explanation)")
    has_my_explanation: bool = SchemaField(description="The user wrote their own explanation")
    previous_uid: str | None = SchemaField(description="Previous visible question of the same edition")
    next_uid: str | None


def _subject_ref(subject) -> dict:
    course = subject.course
    return {"id": subject.id, "names": subject.names, "course_id": course.id, "course_names": course.names,
            "field_id": course.field_id}


def link_figures(question: Question, text: str) -> str:
    """Point figure links in the markdown at the stored files."""
    for fig in question.figures.all():
        text = text.replace(f"]({fig.ref})", f"]({fig.file.url})")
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
        "annulled": q.annulled, "stats": q.stats,
        "subject": _subject_ref(label.subject) if label and label.subject else None,
        "secondary_subjects": [_subject_ref(s) for s in label.secondary_subjects.all()] if label else [],
        "record": record, "flashcard": q.is_flashcard, "has_explanation": bool(q.explanation.strip()),
        "has_my_explanation": bool(record and record.explanation.strip()),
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
