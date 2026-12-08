"""A deck's statistics for its owner: aggregates over its students (with access, and answers on it), never one
student's data.

Shown only once the deck has `TEACHING_MIN_STUDENTS` students (5 in production, 1 in development): with fewer,
the totals would describe identifiable people. The deck's owner and admins are not students, so their own
answers are left out.
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from django.conf import settings
from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.utils import timezone

from content.models import AccessGrant, ExamEdition, Question
from study.models import Attempt
from study.stats import user_tz

PER_DAY = 30  # the answers-per-day chart
HARDEST_MIN_ANSWERS = 3  # a card needs this many graded answers before its wrong rate means anything
HARDEST_LIMIT = 10


@dataclass
class DeckStats:
    students: int
    min_students: int
    available: bool
    active_7d: int | None = None
    active_30d: int | None = None
    answers_30d: int | None = None
    correct_rate_30d: float | None = None
    per_day: list[dict] = field(default_factory=list)
    hardest: list[dict] = field(default_factory=list)
    subjects: list[dict] = field(default_factory=list)


def students_of(deck: ExamEdition):
    """User ids of the deck's students: active access (to the deck, or to its owner's catalog) and at least one
    answer on its cards, its owner excluded. Every subscriber of a catalog has access to every deck in it, so
    access alone would count students who never opened this one, and let the minimum be met by people the totals
    say nothing about."""
    access = Q(edition=deck) | Q(teacher_id=deck.owner_id) if deck.owner_id else Q(edition=deck)
    with_access = AccessGrant.objects.active().filter(access).values("user_id")
    studied = Attempt.objects.filter(question__edition=deck, user_id__in=with_access)
    if deck.owner_id:
        studied = studied.exclude(user_id=deck.owner_id)
    return studied.values_list("user_id", flat=True).distinct()


def _rate(correct: int, graded: int) -> float | None:
    return round(correct / graded, 3) if graded else None


def deck_stats(deck: ExamEdition, viewer, now: datetime | None = None) -> DeckStats:
    now = now or timezone.now()
    students = list(students_of(deck))
    minimum = settings.TEACHING_MIN_STUDENTS
    if len(students) < minimum:
        return DeckStats(len(students), minimum, False)

    tz = user_tz(viewer)
    today = now.astimezone(tz).date()
    attempts = Attempt.objects.filter(question__edition=deck, user_id__in=students)
    month = attempts.filter(created_at__gte=now - timedelta(days=30))
    totals = month.aggregate(answers=Count("id"), graded=Count("id", filter=Q(is_correct__isnull=False)),
                             correct=Count("id", filter=Q(is_correct=True)))

    first_day = today - timedelta(days=PER_DAY - 1)
    by_day = dict(attempts.filter(created_at__gte=now - timedelta(days=PER_DAY + 1))
                  .annotate(day=TruncDate("created_at", tzinfo=tz)).values("day")
                  .annotate(n=Count("id")).values_list("day", "n"))
    per_day = [{"day": first_day + timedelta(days=i), "answers": by_day.get(first_day + timedelta(days=i), 0)}
               for i in range(PER_DAY)]

    graded = attempts.filter(is_correct__isnull=False)
    rows = (graded.values("question").annotate(answers=Count("id"), wrong=Count("id", filter=Q(is_correct=False)))
            .filter(answers__gte=HARDEST_MIN_ANSWERS, wrong__gt=0))
    rows = sorted(rows, key=lambda r: (-r["wrong"] / r["answers"], -r["answers"]))[:HARDEST_LIMIT]
    questions = Question.objects.in_bulk([r["question"] for r in rows])
    from content.api import _excerpt  # the lists' excerpt, so a card reads the same everywhere

    hardest = [{"uid": questions[r["question"]].uid, "number": questions[r["question"]].number,
                "excerpt": _excerpt(questions[r["question"]].stem), "answers": r["answers"],
                "wrong_rate": round(r["wrong"] / r["answers"], 3)} for r in rows]

    subjects = [{"id": r["subject"], "names": r["subject__names"], "answers": r["answers"],
                 "correct_rate": _rate(r["correct"], r["answers"])}
                for r in graded.filter(subject__isnull=False).values("subject", "subject__names")
                .annotate(answers=Count("id"), correct=Count("id", filter=Q(is_correct=True))).order_by("-answers")]

    def active(days: int) -> int:
        return attempts.filter(created_at__gte=now - timedelta(days=days)).values("user").distinct().count()

    return DeckStats(len(students), minimum, True, active(7), active(30), totals["answers"],
                     _rate(totals["correct"], totals["graded"]), per_day, hardest, subjects)
