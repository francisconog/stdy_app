"""Study endpoints: answering and rating, the repeat queue, study sessions. All rules live in study/services.py."""
from datetime import date, datetime, timedelta
from uuid import UUID

from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.translation import gettext as _
from ninja import Field as SchemaField
from ninja import Query, Router, Schema, Status

from brands.hosts import brand_id
from content.api import Error, ExplanationIn, ExplanationOut, QuestionFilters, explanation_out
from content.models import ItemType, Question
from study import services, stats
from study.models import Attempt, Card, Mode, QuestionRecord, ReviewLog, StudySession

router = Router(tags=["study"])

Response = str | list[str] | list[bool] | int | float | None
RATING_NAMES = {1: "again", 2: "hard", 3: "good", 4: "easy"}


class CardOut(Schema):
    subject_id: str | None = SchemaField(description="The subject this card schedules (exam questions)")
    question_uid: str | None = SchemaField(description="The flashcard this card schedules")
    due: datetime
    stability: float | None
    reps: int


class RatingOption(Schema):
    rating: int = SchemaField(description="1 Again, 2 Hard, 3 Good, 4 Easy")
    name: str
    due: datetime = SchemaField(description="Next review (of the subject, or of the flashcard) if this rating is chosen")


def _card(attempt: Attempt) -> dict | None:
    review = ReviewLog.objects.filter(attempt=attempt).select_related("card__question").first()
    if not review:
        return None
    c = review.card
    return {"subject_id": c.subject_id, "question_uid": c.question.uid if c.question else None, "due": c.due,
            "stability": c.stability, "reps": c.reps}


def _options(attempt: Attempt) -> list[dict]:
    return [{"rating": int(r), "name": RATING_NAMES[int(r)], "due": due}
            for r, due in services.rating_options(attempt).items()]


# --- answering ---------------------------------------------------------------------------------------
class AttemptIn(Schema):
    response: Response = SchemaField(description="'B' for single choice; ['A','C'] multiple select; ...")
    time_spent_ms: int | None = SchemaField(None, ge=0)
    session_id: int | None = SchemaField(None, description="The study session this answer belongs to")
    client_id: UUID | None = SchemaField(None, description="A random id the device gives the answer: sending it "
                                                           "again (a retry) returns the answer recorded the first "
                                                           "time, never a second one")
    answered_ms_ago: int = SchemaField(0, ge=0, le=services.ANSWER_MAX_AGE // timedelta(milliseconds=1),
                                       description="How long ago it was answered, for an answer sent late from the "
                                                   "device's outbox (measured on the device, so its clock needn't "
                                                   "be right); recorded as of then")
    rating: int | None = SchemaField(None, ge=1, le=4, description="A rating chosen without the connection, applied "
                                                                   "with the answer when it counts for the schedule")


class AttemptOut(Schema):
    id: int
    is_correct: bool | None = SchemaField(description="Null when the question can't be graded (annulled)")
    correct_answer: Response
    annulled: bool
    times_seen: int
    counts_for_schedule: bool = SchemaField(description="False when ungradable, unlabeled, or the same question was "
                                                        "answered in the previous 24 h")
    rating_options: list[RatingOption] = SchemaField(description="Ratings still to choose (Again = repeat soon, Hard, "
                                                                 "Good, Easy; right or wrong answers); empty once "
                                                                 "rated or when it doesn't count")
    card: CardOut | None = SchemaField(description="The subject's FSRS state if already reviewed")
    repeat: bool = SchemaField(description="The question is in the user's repeat queue")


@router.post("/questions/{uid}/attempts", response={201: AttemptOut, 404: Error, 422: Error})
def answer(request, uid: str, data: AttemptIn):
    question = get_object_or_404(Question.objects.visible_to(request.user)
                                 .select_related("label__subject", "edition__exam"), uid=uid)
    if question.kind in ("single_choice", "multiple_select"):
        letters = {a["letter"] for a in question.alternatives}
        given = data.response if isinstance(data.response, list) else [data.response]
        if not all(isinstance(r, str) and r.upper() in letters for r in given):
            return Status(422, {"detail": _("The answer must be one of %(letters)s.") % {"letters": ", ".join(sorted(letters))}})
    session = None
    if data.session_id is not None:
        session = get_object_or_404(StudySession, pk=data.session_id, user=request.user)
    given = {"time_spent_ms": data.time_spent_ms, "mode": session.mode if session else Mode.PRACTICE,
             "session": session, "rating": data.rating,
             "now": timezone.now() - timedelta(milliseconds=data.answered_ms_ago)}
    try:
        attempt = (services.record_once(request.user, question, data.response, client_id=data.client_id, **given)
                   if data.client_id else services.record_attempt(request.user, question, data.response, **given))
    except services.StudyError as e:
        return Status(422, {"detail": str(e)})
    record = QuestionRecord.objects.get(user=request.user, question=question)
    return Status(201, {
        "id": attempt.id, "is_correct": attempt.is_correct, "correct_answer": question.answer,
        "annulled": question.annulled, "times_seen": record.times_seen,
        "counts_for_schedule": attempt.counts_for_schedule, "rating_options": _options(attempt),
        "card": _card(attempt), "repeat": record.repeat_requested_at is not None,
    })


class RatingIn(Schema):
    rating: int = SchemaField(ge=1, le=4, description="1 Again (also queues the question: repeat soon), 2 Hard, "
                                                    "3 Good, 4 Easy")


@router.post("/attempts/{attempt_id}/rating", response={200: CardOut, 404: Error, 422: Error})
def rate(request, attempt_id: int, data: RatingIn):
    attempt = get_object_or_404(Attempt.objects.select_related("subject"), pk=attempt_id, user=request.user)
    try:
        services.rate_attempt(attempt, data.rating)
    except services.StudyError as e:
        return Status(422, {"detail": str(e)})
    return Status(200, _card(attempt))


class RepeatIn(Schema):
    repeat: bool


class RepeatOut(Schema):
    repeat: bool


@router.put("/questions/{uid}/repeat", response={200: RepeatOut, 404: Error})
def repeat(request, uid: str, data: RepeatIn):
    """Put the question in (or take it out of) the user's repeat queue."""
    question = get_object_or_404(Question.objects.visible_to(request.user), uid=uid)
    record = services.set_repeat(request.user, question, data.repeat)
    return Status(200, {"repeat": record.repeat_requested_at is not None})


@router.put("/questions/{uid}/explanation/mine", response={200: ExplanationOut, 404: Error})
def save_my_explanation(request, uid: str, data: ExplanationIn):
    """The user's own explanation, shown to them instead of the default. Empty text removes it."""
    question = get_object_or_404(Question.objects.visible_to(request.user), uid=uid)
    services.set_explanation(request.user, question, data.text)
    return Status(200, explanation_out(question, request.user))


# --- study sessions ------------------------------------------------------------------------------------
class Overview(Schema):
    questions: int = SchemaField(description="Gradable questions and flashcards matching the filters")
    new: int = SchemaField(description="Of those, never answered")
    due_subjects: int = SchemaField(description="Subjects of those questions whose FSRS review is due")
    due_flashcards: int = SchemaField(description="Of those flashcards, due for review now")
    repeat: int = SchemaField(description="Of those, in the repeat queue")


@router.get("/study/overview", response=Overview)
def overview(request, filters: Query[QuestionFilters]):
    """What a study session with these filters would draw from."""
    session = StudySession(user=request.user,  # not saved
                           settings={"filters": filters.dict(), "brand": brand_id(request)})
    scope = services.with_my_record(services.session_scope(session), request.user)
    questions = scope.exclude(edition__exam__item_type=ItemType.FLASHCARD)
    due = services.due_subjects(request.user).filter(subject__in=questions.values("label__subject"))
    due_flashcards = Card.objects.filter(user=request.user, suspended=False, due__lte=timezone.now(),
                                         question__in=scope.values("pk"))
    return {"questions": scope.count(), "new": scope.filter(my_last_seen__isnull=True).count(),
            "due_subjects": due.count(), "due_flashcards": due_flashcards.count(),
            "repeat": scope.filter(my_repeat_at__isnull=False).count()}


class DeckOut(Schema):
    exam: str
    edition: str
    title: str
    cards: int
    new: int = SchemaField(description="Never answered")
    due: int = SchemaField(description="Due for review now (learning steps included)")
    learning: int = SchemaField(description="Of the due ones, in a learning step")
    next_due: datetime | None = SchemaField(description="The deck's next review, due or not")
    in_learning: int = SchemaField(description="Answered, still in learning steps (due or not)")
    learned: int = SchemaField(description="Out of the learning steps")
    in_revision: bool = SchemaField(description="Its teacher moved it back to draft to revise it: cards may change")


@router.get("/study/decks", response=list[DeckOut])
def decks(request):
    """The flashcard decks the user can study, with what's waiting in each."""
    return [vars(d) for d in services.decks(request.user, brand_id(request))]


class SessionIn(Schema):
    filters: QuestionFilters = SchemaField(default_factory=QuestionFilters)


class SessionOut(Schema):
    id: int
    mode: str
    filters: dict
    started_at: datetime
    ended_at: datetime | None
    answered: int
    correct: int


def _session_out(session: StudySession) -> dict:
    attempts = session.attempts.all()
    return {"id": session.id, "mode": session.mode, "filters": session.settings.get("filters", {}),
            "started_at": session.started_at, "ended_at": session.ended_at, "answered": attempts.count(),
            "correct": attempts.filter(is_correct=True).count()}


@router.post("/study/sessions", response={201: SessionOut})
def start(request, data: SessionIn):
    session = services.start_session(request.user, data.filters.dict(), brand_id=brand_id(request))
    return Status(201, _session_out(session))


def _own_session(request, session_id: int) -> StudySession:
    return get_object_or_404(StudySession, pk=session_id, user=request.user)


@router.get("/study/sessions/{session_id}", response=SessionOut)
def session_detail(request, session_id: int):
    return _session_out(_own_session(request, session_id))


class AheadOut(Schema):
    uid: str
    reason: str
    answer: Response = SchemaField(description="The answer key, to grade the answer on the device if the "
                                               "connection drops")


class NextOut(Schema):
    uid: str | None = SchemaField(description="Null when nothing is left in the session")
    reason: str | None = SchemaField(description="learning (flashcard step) | repeat | due | new | review")
    answer: Response = SchemaField(None, description="The answer key, to grade the answer on the device if the "
                                                     "connection drops")
    ahead: list[AheadOut] = SchemaField(description="The items after this one (as many as asked for), for "
                                                    "going on without the connection")


def _ahead(pick: services.Pick) -> dict:
    return {"uid": pick.question.uid, "reason": pick.reason, "answer": pick.question.answer}


@router.get("/study/sessions/{session_id}/next", response=NextOut)
def session_next(request, session_id: int, ahead: int = Query(0, ge=0, le=services.AHEAD_MAX)):
    """The item to serve now, and with `ahead`, that many after it (each pick costs the same queries again, so the
    device asks only when it holds few)."""
    session = _own_session(request, session_id)
    picks = [] if session.ended_at else services.ahead_in_session(session, 1 + ahead)
    if not picks:
        return {"uid": None, "reason": None, "answer": None, "ahead": []}
    return {**_ahead(picks[0]), "ahead": [_ahead(p) for p in picks[1:]]}


class SkipIn(Schema):
    uid: str


@router.post("/study/sessions/{session_id}/skip", response={204: None, 404: Error})
def session_skip(request, session_id: int, data: SkipIn):
    session = _own_session(request, session_id)
    services.skip(session, get_object_or_404(Question.objects.visible_to(request.user), uid=data.uid))
    return Status(204, None)


class SubjectResultOut(Schema):
    subject_id: str
    answered: int
    correct: int
    due: datetime | None


class SummaryOut(Schema):
    answered: int
    graded: int
    correct: int
    accuracy: float | None
    subjects: list[SubjectResultOut]
    ended_at: datetime | None


@router.post("/study/sessions/{session_id}/end", response=SummaryOut)
def session_end(request, session_id: int):
    session = _own_session(request, session_id)
    summary = services.end_session(session, timezone.now())
    return {**vars(summary), "subjects": [vars(s) for s in summary.subjects], "ended_at": session.ended_at}


# --- home page -------------------------------------------------------------------------------------------
class TodayOut(Schema):
    due_subjects: int = SchemaField(description="Subjects due for review (exam questions)")
    due_flashcards: int
    repeat: int = SchemaField(description="Questions in the repeat queue")
    new_questions: int
    new_flashcards: int
    answered: int = SchemaField(description="Answers given today (the user's day)")
    correct: int
    daily_goal: int | None


class DayOut(Schema):
    date: date
    answers: int
    correct: int


class ActivityOut(Schema):
    start: date = SchemaField(description="First day of the calendar")
    today: date = SchemaField(description="Today, in the user's time zone")
    streak: int = SchemaField(description="Days in a row with answers, up to today (or yesterday)")
    longest_streak: int
    days: list[DayOut] = SchemaField(description="Only days with answers")


class TotalsOut(Schema):
    answers: int
    correct: int
    minutes: int = SchemaField(description="Time spent answering (each answer counts at most 5 minutes)")


class ForecastDay(Schema):
    date: date
    subjects: int = SchemaField(description="Subject reviews due that day (overdue ones count today)")
    flashcards: int


class WeakSpot(Schema):
    subject_id: str
    item_type: ItemType
    answers: int = SchemaField(description="Graded answers in the last 90 days")
    correct: int


class NextExam(Schema):
    name: str
    exam: str | None
    date: date
    days: int


class HomeOut(Schema):
    today: TodayOut
    activity: ActivityOut
    week: TotalsOut = SchemaField(description="The last 7 days, today included")
    previous_week: TotalsOut = SchemaField(description="The 7 days before")
    forecast: list[ForecastDay]
    decks: list[DeckOut]
    weak: list[WeakSpot] = SchemaField(description="Subjects answered wrong most often lately (worst first)")
    flagged: int
    next_exam: NextExam | None = SchemaField(description="The nearest target exam with a date")


@router.get("/study/home", response=HomeOut)
def home(request):
    """Everything the home page shows, in one call."""
    h = stats.home(request.user)
    return {**vars(h), "decks": [vars(d) for d in h.decks], "week": vars(h.week),
            "previous_week": vars(h.previous_week)}


class SubjectProgress(Schema):
    subject_id: str
    questions: int = SchemaField(description="Exam questions the user can see (of the exam, if filtered)")
    seen: int = SchemaField(description="Of those, answered at least once")
    answers: int = SchemaField(description="Graded answers to those questions")
    correct: int
    retrievability: float | None = SchemaField(description="FSRS chance of recalling the subject now; null if never reviewed")
    due: datetime | None = SchemaField(description="The subject's next review")


@router.get("/study/progress", response=list[SubjectProgress])
def progress(request, exam: str | None = None):
    """Per subject with exam questions: how far the user got (optionally within one exam)."""
    return stats.progress(request.user, exam)
