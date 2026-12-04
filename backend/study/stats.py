"""The home page's numbers: what's waiting today, activity, progress per subject, decks, the next days, weak spots.

Read-only; everything is the user's own data, limited to content they can still see (`visible_to`), except the
activity history (their answers, whatever happened to the content since). Days are the user's days: the time
zone the app saved from their browser (`Profile.time_zone`), else the server's.
"""
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db.models import Case, Count, F, IntegerField, Q, Sum, When
from django.db.models.functions import TruncDate
from django.utils import timezone

from accounts.models import Profile, TargetExam
from content.models import ItemType, Question
from study import services
from study.models import Attempt, Card, QuestionRecord

ACTIVITY_DAYS = 26 * 7  # the calendar: half a year
TIME_CAP_MS = 5 * 60_000  # one answer counts at most 5 minutes of study time (a tab left open isn't studying)
FORECAST_DAYS = 7
WEAK_WINDOW = timedelta(days=90)  # weak spots look at recent answers, so improving shows
WEAK_MIN_ANSWERS = 5
WEAK_LIMIT = 5


def user_tz(user) -> ZoneInfo:
    name = Profile.objects.filter(user=user).values_list("time_zone", flat=True).first()
    try:
        return ZoneInfo(name or settings.TIME_ZONE)
    except (ValueError, KeyError):
        return ZoneInfo(settings.TIME_ZONE)


def day_start(day: date, tz: ZoneInfo) -> datetime:
    return datetime.combine(day, time.min, tzinfo=tz)


def streaks(days: list[date], today: date) -> tuple[int, int]:
    """(current, longest) runs of consecutive days with answers. The current streak still counts when the last
    answer was yesterday: today isn't over."""
    longest = run = 0
    previous = None
    for day in sorted(set(days)):
        run = run + 1 if previous and day - previous == timedelta(days=1) else 1
        longest, previous = max(longest, run), day
    current = run if previous and today - previous <= timedelta(days=1) else 0
    return current, longest


@dataclass
class Totals:
    answers: int = 0
    correct: int = 0
    minutes: int = 0


@dataclass
class Home:
    today: dict
    activity: dict
    forecast: list[dict]
    decks: list
    weak: list[dict]
    flagged: int
    next_exam: dict | None = None
    week: Totals = field(default_factory=Totals)
    previous_week: Totals = field(default_factory=Totals)


def _totals(attempts) -> Totals:
    row = attempts.aggregate(answers=Count("id"), correct=Count("id", filter=Q(is_correct=True)), ms=Sum(_capped_ms()))
    return Totals(row["answers"], row["correct"], round((row["ms"] or 0) / 60_000))


def _capped_ms():
    return Case(When(time_spent_ms__gt=TIME_CAP_MS, then=TIME_CAP_MS), default=F("time_spent_ms"),
                output_field=IntegerField())


def home(user, now: datetime | None = None) -> Home:
    now = now or timezone.now()
    tz = user_tz(user)
    today = now.astimezone(tz).date()
    visible = Question.objects.visible_to(user).filter(annulled=False)
    questions = visible.filter(edition__exam__item_type=ItemType.QUESTION)
    seen = QuestionRecord.objects.filter(user=user, times_seen__gt=0).values("question")
    attempts = Attempt.objects.filter(user=user)

    # today
    subjects = questions.filter(label__subject__isnull=False).values("label__subject")
    due_subjects = services.due_subjects(user, now).filter(subject__in=subjects).count()
    decks = services.decks(user, now=now)
    answered_today = attempts.filter(created_at__gte=day_start(today, tz))
    profile = Profile.objects.filter(user=user).first()
    repeat = QuestionRecord.objects.filter(user=user, repeat_requested_at__isnull=False,
                                           question__in=questions.values("pk")).count()
    today_out = {
        "due_subjects": due_subjects, "due_flashcards": sum(d.due for d in decks), "repeat": repeat,
        "new_questions": questions.exclude(pk__in=seen).count(), "new_flashcards": sum(d.new for d in decks),
        "answered": answered_today.count(), "correct": answered_today.filter(is_correct=True).count(),
        "daily_goal": profile.daily_goal if profile else None,
    }

    # activity: answers per day (the calendar), streaks, this week against the one before
    first_day = today - timedelta(days=ACTIVITY_DAYS - 1)
    per_day = (attempts.filter(created_at__gte=day_start(first_day, tz))
               .annotate(day=TruncDate("created_at", tzinfo=tz)).values("day").order_by("day")
               .annotate(answers=Count("id"), correct=Count("id", filter=Q(is_correct=True))))
    all_days = list(attempts.annotate(day=TruncDate("created_at", tzinfo=tz)).values_list("day", flat=True).distinct())
    current, longest = streaks(all_days, today)
    week_start = day_start(today - timedelta(days=6), tz)
    activity = {"start": first_day, "today": today, "streak": current, "longest_streak": longest,
                "days": [{"date": r["day"], "answers": r["answers"], "correct": r["correct"]} for r in per_day]}

    # the next days: reviews per day (overdue ones count today)
    forecast = {today + timedelta(days=i): {"subjects": 0, "flashcards": 0} for i in range(FORECAST_DAYS)}
    horizon = day_start(today + timedelta(days=FORECAST_DAYS), tz)
    cards = Card.objects.filter(user=user, suspended=False, due__lt=horizon).filter(
        Q(subject__in=subjects) | Q(question__in=visible.filter(edition__exam__item_type=ItemType.FLASHCARD)))
    for subject_id, due in cards.values_list("subject_id", "due"):
        day = max(due.astimezone(tz).date(), today)
        forecast[day]["subjects" if subject_id else "flashcards"] += 1

    # weak spots: subjects answered wrong most often lately
    weak = (attempts.filter(created_at__gte=now - WEAK_WINDOW, subject__isnull=False, is_correct__isnull=False,
                            question__in=visible.values("pk"))
            .values("subject", item_type=F("question__edition__exam__item_type")).order_by()
            .annotate(answers=Count("id"), correct=Count("id", filter=Q(is_correct=True)))
            .filter(answers__gte=WEAK_MIN_ANSWERS))
    weak = sorted((w for w in weak if w["correct"] < w["answers"]),
                  key=lambda w: (w["correct"] / w["answers"], -w["answers"]))[:WEAK_LIMIT]

    target = (TargetExam.objects.filter(user=user, date__gte=today).order_by("date", "position").first())
    return Home(
        today=today_out, activity=activity,
        forecast=[{"date": d, **counts} for d, counts in forecast.items()],
        decks=decks,
        weak=[{"subject_id": w["subject"], "item_type": w["item_type"], "answers": w["answers"],
               "correct": w["correct"]} for w in weak],
        flagged=QuestionRecord.objects.filter(user=user, flagged=True, question__in=visible.values("pk")).count(),
        next_exam={"name": target.name, "exam": target.exam_id, "date": target.date,
                   "days": (target.date - today).days} if target else None,
        week=_totals(attempts.filter(created_at__gte=week_start)),
        previous_week=_totals(attempts.filter(created_at__gte=week_start - timedelta(days=7),
                                              created_at__lt=week_start)),
    )


def progress(user, exam: str | None = None, now: datetime | None = None) -> list[dict]:
    """Per subject with exam questions the user can see (of one exam, if given): how many there are, how many
    the user has answered, their accuracy there, and the subject's memory (FSRS: chance of recalling it now and
    its next review; the subject's card is shared by every exam)."""
    now = now or timezone.now()
    scope = Question.objects.visible_to(user).filter(edition__exam__item_type=ItemType.QUESTION, annulled=False,
                                                       label__subject__isnull=False)
    if exam:
        scope = scope.filter(edition__exam=exam)
    totals = dict(scope.values_list("label__subject").order_by().annotate(n=Count("id")))
    seen = dict(QuestionRecord.objects.filter(user=user, times_seen__gt=0, question__in=scope.values("pk"))
                .values_list("question__label__subject").order_by().annotate(n=Count("id")))
    graded = {r["subject"]: r for r in Attempt.objects.filter(user=user, is_correct__isnull=False,
                                                              question__in=scope.values("pk"), subject__isnull=False)
              .values("subject").order_by().annotate(n=Count("id"), ok=Count("id", filter=Q(is_correct=True)))}
    scheduler = services.profile(user).scheduler()
    cards = {c.subject_id: c for c in Card.objects.filter(user=user, subject__in=list(totals), last_review__isnull=False)}
    out = []
    for subject, total in totals.items():
        card, g = cards.get(subject), graded.get(subject, {})
        out.append({"subject_id": subject, "questions": total, "seen": seen.get(subject, 0),
                    "answers": g.get("n", 0), "correct": g.get("ok", 0),
                    "retrievability": scheduler.get_card_retrievability(card.to_fsrs(), now) if card else None,
                    "due": card.due if card else None})
    return out
