"""Question selection shared by the browse list (content/api.py) and study sessions (study/services.py), so
both pick exactly the same questions for the same filters."""
from django.db.models import Q, QuerySet

FILTER_KEYS = ("type", "board", "exam", "edition", "field", "course", "subject", "status", "q")
STATUSES = ("unseen", "seen", "wrong", "flagged", "repeat")


def filter_questions(qs: QuerySet, user, filters: dict) -> QuerySet:
    """Apply the list/session filters to a Question queryset. Unknown or empty filters are ignored.

    type: question | flashcard (the exam's item type: the app's Exams and Flashcards sections);
    board: exam board slug (the edition's own board, else its exam's);
    exam, edition: exam slug and edition id; field / course / subject: taxonomy ids (the most specific wins);
    status: unseen | seen (answered at least once) | wrong (last answer wrong) | flagged | repeat (in the
    user's repeat queue);
    q: text in the statement or uid. Licensing is the caller's job (start from `visible_to(user)`).
    """
    from study.models import QuestionRecord  # study depends on content, not the other way round

    f = {k: v for k, v in filters.items() if v not in (None, "")}
    if f.get("type"):
        qs = qs.filter(edition__exam__item_type=f["type"])
    if f.get("board"):
        own, inherited = Q(edition__board_id=f["board"]), Q(edition__board__isnull=True, edition__exam__board_id=f["board"])
        qs = qs.filter(own | inherited)
    if f.get("exam"):
        qs = qs.filter(edition__exam_id=f["exam"])
    if f.get("edition"):
        qs = qs.filter(edition__edition=f["edition"])
    if f.get("subject"):
        qs = qs.filter(label__subject_id=f["subject"])
    elif f.get("course"):
        qs = qs.filter(label__subject__course_id=f["course"])
    elif f.get("field"):
        qs = qs.filter(label__subject__course__field_id=f["field"])
    if f.get("q"):
        qs = qs.filter(Q(stem__icontains=f["q"]) | Q(uid__icontains=f["q"]))
    mine = QuestionRecord.objects.filter(user=user)
    answered = mine.filter(times_seen__gt=0)  # a record alone (repeat queue, own explanation) isn't "seen"
    match f.get("status"):
        case "unseen":
            qs = qs.exclude(pk__in=answered.values("question"))
        case "seen":
            qs = qs.filter(pk__in=answered.values("question"))
        case "wrong":
            qs = qs.filter(pk__in=mine.filter(last_correct=False).values("question"))
        case "flagged":
            qs = qs.filter(pk__in=mine.filter(flagged=True).values("question"))
        case "repeat":
            qs = qs.filter(pk__in=mine.filter(repeat_requested_at__isnull=False).values("question"))
    return qs
