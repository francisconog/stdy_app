"""Study logic: grading, recording attempts, ratings, FSRS scheduling, the repeat queue, study sessions,
mastery.

The API and anything else that records answers must go through these functions, so the rules live in one
place. What gets scheduled follows from the item type (content.models.ItemType), never from a user setting:
**exam questions** review their *subject's* card (learn the skill, not "question X is (a)"); **flashcards**
review their *own* card, with Anki-like short learning steps (recall is the point).

- every answer is an `Attempt` (whatever the mode: browsing or a study session weigh the same) and updates the
  user's `QuestionRecord` for that question;
- an answer **counts for the schedule** when it's gradable (not annulled/open) and, for a question, the
  question has a subject and the user didn't answer that same question in the previous 24 h: re-answering a
  question whose answer you just saw isn't learning. The exception is a question from the user's repeat
  queue: bringing it back soon is what they asked for, so it counts. A flashcard answer always counts (FSRS
  handles same-day reviews). Answers that don't count are still recorded and count in statistics;
- an answer that counts waits for the user's rating (`rate_attempt`), right or wrong: Again ("Repeat") /
  Hard / Good / Easy, each previewed with the next review it would give the subject (`rating_options`). A
  wrong answer may be rated Good (misread it, or the explanation showed it was easy). An unrated answer
  leaves the schedule alone;
- the repeat queue (questions only) is per question and only filled by the user, never automatically, so
  questions aren't memorized by heart: rating Again puts the question in it, Hard/Good/Easy take it out, and so
  does a right answer that doesn't count; `set_repeat` toggles it directly. A flashcard rated Again needs no
  queue: its own learning step brings it back in minutes;
- a flashcard whose answer a new version of its deck changed starts over for everyone (`restart_cards`): what
  they learned no longer holds; their history stays;
- study sessions serve, within the session's filters (`next_in_session`): flashcards in a learning step, the
  repeat queue, due reviews (flashcards and subjects, most overdue first) with every 4th item a new one, new
  items, then questions seen longest ago; a few items ahead too (`ahead_in_session`), so a session goes on
  through a dropped connection;
- answers given without the connection arrive late, from the device's outbox: each carries an id
  (`record_once`: a retry never counts twice) and is recorded as of when it was given, its rating with it.
"""
import copy
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import fsrs
from django.db import IntegrityError, transaction
from django.db.models import Count, Exists, Min, OuterRef, Q, QuerySet, Subquery
from django.utils import timezone
from django.utils.translation import gettext

from content.models import ExamEdition, ItemType, Question, Subject
from content.queries import FILTER_KEYS, filter_questions
from study.models import Attempt, Card, FsrsProfile, Mode, QuestionRecord, ReviewLog, StudySession

REVIEW_COOLDOWN = timedelta(hours=24)  # re-answering the same question within this doesn't move the schedule
QUESTION_COOLDOWN = timedelta(days=2)  # don't show a question again within this window if others are available
ANSWER_MAX_AGE = timedelta(days=7)  # an answer sent later than this from the device's outbox is refused
AHEAD_MAX = 5  # the most items a session serves ahead (`ahead_in_session`)
REPEAT_GAP = 3  # a repeat-queue question comes back after at least this many other questions in a session
NEW_EVERY = 4  # while reviews are due, every 4th item of a session is a new one, so new items don't starve
LEARN_AHEAD = timedelta(minutes=20)  # with nothing else left, a flashcard in a learning step may come this early
RATINGS = (fsrs.Rating.Again, fsrs.Rating.Hard, fsrs.Rating.Good, fsrs.Rating.Easy)  # for right and wrong answers


class StudyError(ValueError):
    """A request that breaks a study rule (rating twice, rating a wrong answer Easy, ...)."""


# --- grading -----------------------------------------------------------------------------------------
def grade(question: Question, response) -> bool | None:
    """True/False for gradable answers; None when the question can't be graded (annulled, open, no key)."""
    if question.annulled or question.answer is None or response is None or question.kind == "open":
        return None
    answer = question.answer
    match question.kind:
        case "single_choice":
            return str(response).strip().upper() == str(answer).strip().upper()
        case "multiple_select":
            return {str(r).upper() for r in response} == {str(a).upper() for a in answer}
        case "true_false_items":
            return [bool(r) for r in response] == [bool(a) for a in answer]
        case "numeric":
            try:
                return abs(float(response) - float(answer)) < 1e-9
            except (TypeError, ValueError):
                return str(response).strip() == str(answer).strip()
    return None


# --- recording and rating ----------------------------------------------------------------------------
def profile(user) -> FsrsProfile:
    return FsrsProfile.objects.get_or_create(user=user)[0]


def counts_for_schedule(user, question: Question, subject: Subject | None, is_correct: bool | None,
                        now: datetime, queued: bool = False) -> bool:
    if is_correct is None:
        return False
    if question.is_flashcard:
        return True
    if subject is None:
        return False
    if queued:  # in the user's repeat queue: coming back soon is the point
        return True
    recently = Attempt.objects.filter(user=user, question=question, created_at__gt=now - REVIEW_COOLDOWN,
                                      created_at__lte=now)
    return not recently.exists()


@transaction.atomic
def record_attempt(user, question: Question, response, *, time_spent_ms: int | None = None,
                   mode: str = Mode.PRACTICE, session: StudySession | None = None,
                   rating: fsrs.Rating | int | None = None, now: datetime | None = None,
                   client_id=None) -> Attempt:
    """Store an answer and update the question record. An answer that counts for the schedule waits for
    `rate_attempt`, unless `rating` is given here. `now` may be in the past (an answer sent late from the
    device): the record keeps its latest answer."""
    now = now or timezone.now()
    subject = getattr(getattr(question, "label", None), "subject", None)
    is_correct = grade(question, response)
    record, _ = QuestionRecord.objects.select_for_update().get_or_create(user=user, question=question)
    queued = record.repeat_requested_at is not None and record.repeat_requested_at < now
    eligible = counts_for_schedule(user, question, subject, is_correct, now, queued=queued)
    attempt = Attempt.objects.create(user=user, question=question, session=session, mode=mode, response=response,
                                     is_correct=is_correct, time_spent_ms=time_spent_ms, subject=subject,
                                     counts_for_schedule=eligible, client_id=client_id)
    Attempt.objects.filter(pk=attempt.pk).update(created_at=now)  # auto_now_add ignores explicit values
    attempt.created_at = now

    record.times_seen += 1
    record.times_correct += bool(is_correct)
    record.first_seen_at = min(record.first_seen_at or now, now)
    if record.last_seen_at is None or now >= record.last_seen_at:  # not an older answer arriving late
        record.last_seen_at, record.last_correct = now, is_correct
    if is_correct and queued:
        record.repeat_requested_at = None  # got it right after asking to repeat it (rating Again puts it back)
    record.save()

    if eligible and rating is not None:
        rate_attempt(attempt, rating)
    return attempt


def record_once(user, question: Question, response, *, client_id, rating: fsrs.Rating | int | None = None,
                **kwargs) -> Attempt:
    """`record_attempt`, once per `client_id` (the id the device gave the answer): a retry returns the answer
    recorded the first time, and rates it if it wasn't rated yet and the retry carries a rating (an answer sent,
    its response lost, then rated without the connection)."""
    existing = Attempt.objects.filter(user=user, client_id=client_id).first()
    if existing is None:
        try:
            return record_attempt(user, question, response, client_id=client_id, rating=rating, **kwargs)
        except IntegrityError:  # the same answer arriving twice at once: the other request recorded it
            existing = Attempt.objects.get(user=user, client_id=client_id)
    if existing.question_id != question.pk:
        raise StudyError(gettext("This answer id was already used for another question."))
    if rating is not None and existing.counts_for_schedule and not is_rated(existing):
        rate_attempt(existing, rating)
    return existing


def is_rated(attempt: Attempt) -> bool:
    return ReviewLog.objects.filter(attempt=attempt).exists()


@transaction.atomic  # the card row is locked (select_for_update) while it's updated
def rate_attempt(attempt: Attempt, rating: fsrs.Rating | int) -> Card:
    """Apply the user's rating of an answer to its FSRS card: the flashcard's own, or the question's subject's
    (once per attempt). For a question, Again also puts it in the repeat queue ("Repeat") and Hard/Good/Easy
    take it out."""
    rating = fsrs.Rating(rating)
    if not attempt.counts_for_schedule:
        raise StudyError(gettext("This answer doesn't count for the schedule (ungradable, no subject, or the same "
                           "question was answered in the previous 24 hours)."))
    if is_rated(attempt):
        raise StudyError(gettext("This answer was already rated."))
    target = target_of(attempt.question)
    card = review(attempt.user, target, rating, now=attempt.created_at, attempt=attempt,
                  duration_ms=attempt.time_spent_ms)
    if not isinstance(target, Question):
        set_repeat(attempt.user, attempt.question, rating == fsrs.Rating.Again, now=attempt.created_at)
    return card


Target = Subject | Question  # what a card schedules: a subject (exam questions) or a flashcard


def target_of(question: Question) -> Target | None:
    """What answering `question` reviews: the flashcard itself, or the question's subject (None: unlabeled)."""
    if question.is_flashcard:
        return question
    return getattr(getattr(question, "label", None), "subject", None)


def _card_of(target: Target) -> dict:
    return {"question": target} if isinstance(target, Question) else {"subject": target}


def preview(user, target: Target, ratings, now: datetime) -> dict[fsrs.Rating, datetime]:
    """When each rating would schedule the target's next review (nothing is saved)."""
    card = Card.objects.filter(user=user, **_card_of(target)).first()
    current = card.to_fsrs() if card else fsrs.Card(due=now)
    scheduler = profile(user).scheduler(flashcard=isinstance(target, Question))
    return {r: scheduler.review_card(copy.deepcopy(current), r, review_datetime=now)[0].due for r in ratings}


def rating_options(attempt: Attempt) -> dict[fsrs.Rating, datetime]:
    """The ratings the user may still give this answer, with the next review each would schedule."""
    if not attempt.counts_for_schedule or is_rated(attempt):
        return {}
    return preview(attempt.user, target_of(attempt.question), RATINGS, attempt.created_at)


@transaction.atomic
def review(user, target: Target, rating: fsrs.Rating | int, *, now: datetime | None = None,
           attempt: Attempt | None = None, duration_ms: int | None = None) -> Card:
    """Apply one FSRS review to the user's card for `target` (created on first review)."""
    now = now or timezone.now()
    card, _ = Card.objects.select_for_update().get_or_create(user=user, **_card_of(target), defaults={"due": now})
    if card.last_review and now < card.last_review:  # an older answer arriving late, after a newer review
        now = card.last_review
    state_before = card.state
    scheduler = profile(user).scheduler(flashcard=isinstance(target, Question))
    new_card, _ = scheduler.review_card(card.to_fsrs(), fsrs.Rating(rating), review_datetime=now)
    card.update_from(new_card)
    card.reps += 1
    if fsrs.Rating(rating) == fsrs.Rating.Again and state_before == Card.State.REVIEW:
        card.lapses += 1
    card.save()
    ReviewLog.objects.create(user=user, card=card, attempt=attempt, rating=int(rating), reviewed_at=now,
                             review_duration_ms=duration_ms, state_before=state_before,
                             stability_after=card.stability, difficulty_after=card.difficulty, due_after=card.due)
    return card


def restart_cards(questions: QuerySet, now: datetime | None = None) -> int:
    """Every student's review of these flashcards starts over: a new version of the deck changed their answer, so
    what was learned no longer holds. The card goes back to its first learning step, due now (served first in the
    next session); answers and review logs stay as history. Returns the number of cards restarted."""
    return Card.objects.filter(question__in=questions).update(
        state=Card.State.LEARNING, step=None, stability=None, difficulty=None, due=now or timezone.now(),
        last_review=None, reps=0, lapses=0)


def set_repeat(user, question: Question, repeat: bool, now: datetime | None = None) -> QuestionRecord:
    """Put the question in (or take it out of) the user's repeat queue."""
    record, _ = QuestionRecord.objects.get_or_create(user=user, question=question)
    record.repeat_requested_at = (now or timezone.now()) if repeat else None
    record.save(update_fields=["repeat_requested_at"])
    return record


def set_explanation(user, question: Question, text: str, now: datetime | None = None) -> QuestionRecord:
    """The user's own explanation of a question (overrides the default for them); empty text removes it.
    Only stored for users who write one, so it stays sparse."""
    record, _ = QuestionRecord.objects.get_or_create(user=user, question=question)
    record.explanation = text.strip()
    record.explanation_updated_at = (now or timezone.now()) if record.explanation else None
    record.save(update_fields=["explanation", "explanation_updated_at"])
    return record


# --- picking questions ---------------------------------------------------------------------------------
def with_my_record(qs: QuerySet, user) -> QuerySet:
    """Annotate the user's record fields (as subqueries: no row duplication, no other users' records)."""
    mine = QuestionRecord.objects.filter(user=user, question=OuterRef("pk"))
    return qs.annotate(my_last_seen=Subquery(mine.values("last_seen_at")[:1]),
                       my_repeat_at=Subquery(mine.values("repeat_requested_at")[:1]))


def random_one(qs: QuerySet):
    """A random row of `qs`, or None. Not `order_by("?")`: that has Postgres draw a random number for every
    matching row (joins and annotations included) and sort them all; this reads only the ids, picks one here and
    loads that row."""
    ids = list(qs.order_by().values_list("pk", flat=True))
    return qs.filter(pk=random.choice(ids)).first() if ids else None


def pick(qs: QuerySet, user, now: datetime, cooldown: timedelta = QUESTION_COOLDOWN) -> Question | None:
    """Never seen > seen longest ago outside the cool-down > seen longest ago."""
    qs = with_my_record(qs, user)
    return (random_one(qs.filter(my_last_seen__isnull=True))
            or qs.filter(my_last_seen__lte=now - cooldown).order_by("my_last_seen").first()
            or qs.order_by("my_last_seen").first())


def due_subjects(user, now: datetime | None = None, limit: int | None = None):
    """The user's subject cards due for review, most overdue first."""
    qs = (Card.objects.filter(user=user, subject__isnull=False, suspended=False, due__lte=now or timezone.now())
          .select_related("subject").order_by("due"))
    return qs[:limit] if limit else qs


def next_question(user, subject: Subject, now: datetime | None = None,
                  cooldown: timedelta = QUESTION_COOLDOWN) -> Question | None:
    """A question to review `subject` with (only questions the user may see; annulled ones skipped)."""
    candidates = (Question.objects.visible_to(user).filter(label__subject=subject, annulled=False)
                  .exclude(edition__exam__item_type=ItemType.FLASHCARD))
    return pick(candidates.select_related("edition", "label"), user, now or timezone.now(), cooldown)


# --- study sessions ------------------------------------------------------------------------------------
def start_session(user, filters: dict, mode: str = Mode.STUDY, brand_id: int | None = None) -> StudySession:
    """brand_id: the brand of the host the session started on; it keeps to that brand's decks (brands/hosts.py)."""
    clean = {k: filters[k] for k in FILTER_KEYS if filters.get(k) not in (None, "")}
    return StudySession.objects.create(user=user, mode=mode,
                                       settings={"filters": clean, "skipped": [], "brand": brand_id})


def session_scope(session: StudySession) -> QuerySet:
    """The questions the session can serve: visible to the user, in the session's brand, gradable, matching its
    filters, not skipped."""
    qs = Question.objects.visible_to(session.user).in_brand(session.settings.get("brand")).filter(annulled=False)
    qs = filter_questions(qs, session.user, session.settings.get("filters", {}))
    return qs.exclude(uid__in=session.settings.get("skipped", []))


@dataclass
class Pick:
    question: Question | None
    reason: str | None  # learning | repeat | due | new | review; None when the session has nothing left


STEPPING = (Card.State.LEARNING, Card.State.RELEARNING)


def next_in_session(session: StudySession, now: datetime | None = None, exclude: set[int] = frozenset()) -> Pick:
    """exclude: question ids not to serve (those already picked ahead)."""
    now = now or timezone.now()
    user = session.user
    scope = with_my_record(session_scope(session).exclude(pk__in=exclude)
                           .select_related("edition__exam", "label"), user)
    flashcards = scope.filter(edition__exam__item_type=ItemType.FLASHCARD)
    questions = scope.exclude(edition__exam__item_type=ItemType.FLASHCARD)
    in_session = list(session.attempts.order_by("-created_at").values_list("question_id", flat=True))
    fresh = questions.exclude(pk__in=set(in_session))  # questions aren't served twice in a session...
    cards = Card.objects.filter(user=user, suspended=False, question__in=flashcards)  # ...flashcards when due

    # 1. flashcards in a learning step, once due: the steps are minutes apart and can't wait
    if card := cards.filter(state__in=STEPPING, due__lte=now).order_by("due").first():
        return Pick(card.question, "learning")
    # 2. the repeat queue: may come back in the same session, after a few other questions
    queued = questions.filter(my_repeat_at__isnull=False).exclude(pk__in=set(in_session[:REPEAT_GAP]))
    if question := queued.order_by("my_repeat_at").first():
        return Pick(question, "repeat")
    # 3. due reviews, most overdue first; every NEW_EVERY-th item a new one, so new items don't wait behind them
    new = _new_item(flashcards, fresh)
    if new and _new_turn(session):
        return Pick(new, "new")
    if due := _due_review(user, cards, fresh, now):
        return Pick(due, "due")
    # 4. never seen
    if new:
        return Pick(new, "new")
    # 5. questions seen before, longest ago first (outside the hold-back when possible)
    seen = fresh.order_by("my_last_seen")
    if question := (seen.filter(my_last_seen__lte=now - QUESTION_COOLDOWN).first() or seen.first()):
        return Pick(question, "review")
    # 6. nothing else: flashcards in a learning step a little early (Anki's "learn ahead")
    if card := cards.filter(state__in=STEPPING, due__lte=now + LEARN_AHEAD).order_by("due").first():
        return Pick(card.question, "learning")
    return Pick(None, None)


def ahead_in_session(session: StudySession, count: int, now: datetime | None = None) -> list[Pick]:
    """The next `count` items, as if each were answered before the next is picked (none twice). The first is
    what `next_in_session` serves; the others let the device go on through a dropped connection. Their order is a
    guess: answers change what comes next (a flashcard rated Again, a new item's turn)."""
    now = now or timezone.now()
    picks: list[Pick] = []
    for _ in range(count):
        picked = next_in_session(session, now, exclude={p.question.pk for p in picks})
        if picked.question is None:
            break
        picks.append(picked)
    return picks


def _new_item(flashcards: QuerySet, fresh_questions: QuerySet) -> Question | None:
    """A never-answered item: flashcards in deck order, questions at random."""
    candidates = [q for q in (flashcards.filter(my_last_seen__isnull=True).order_by("edition", "number").first(),
                              random_one(fresh_questions.filter(my_last_seen__isnull=True))) if q]
    return random.choice(candidates) if candidates else None


def _new_turn(session: StudySession) -> bool:
    """The last NEW_EVERY - 1 items of the session were all reviews (an item is new when it's the user's first
    answer to it)."""
    earlier = Attempt.objects.filter(user=OuterRef("user"), question=OuterRef("question"),
                                     created_at__lt=OuterRef("created_at"))
    last = list(session.attempts.annotate(first=~Exists(earlier)).order_by("-created_at")
                .values_list("first", flat=True)[:NEW_EVERY - 1])
    return len(last) == NEW_EVERY - 1 and not any(last)


def _due_review(user, cards: QuerySet, fresh_questions: QuerySet, now: datetime) -> Question | None:
    """The most overdue review: a flashcard, or a question of a due subject (a different one when possible)."""
    options = []
    if card := cards.filter(state=Card.State.REVIEW, due__lte=now).order_by("due").first():
        options.append((card.due, card.question))
    for subject_card in due_subjects(user, now).filter(subject__in=fresh_questions.values("label__subject")):
        if question := pick(fresh_questions.filter(label__subject_id=subject_card.subject_id), user, now):
            options.append((subject_card.due, question))
            break
    return min(options, key=lambda o: o[0])[1] if options else None


def skip(session: StudySession, question: Question) -> None:
    skipped = session.settings.setdefault("skipped", [])
    if question.uid not in skipped:
        skipped.append(question.uid)
        session.save(update_fields=["settings"])


@dataclass
class SubjectResult:
    subject_id: str
    answered: int
    correct: int
    due: datetime | None


@dataclass
class SessionSummary:
    answered: int
    graded: int
    correct: int
    accuracy: float | None
    subjects: list[SubjectResult] = field(default_factory=list)


def summarize(session: StudySession) -> SessionSummary:
    attempts = session.attempts.all()
    graded = attempts.filter(is_correct__isnull=False)
    rows = (graded.filter(subject__isnull=False).values("subject")
            .annotate(n=Count("id"), ok=Count("id", filter=Q(is_correct=True))).order_by("-n"))
    subjects = [r["subject"] for r in rows]
    due = dict(Card.objects.filter(user=session.user, subject__in=subjects).values_list("subject_id", "due"))
    flashcards_due = (Card.objects.filter(user=session.user, question__label__subject__in=subjects)
                      .values("question__label__subject").annotate(next=Min("due"))
                      .values_list("question__label__subject", "next"))
    for subject, next_due in flashcards_due:  # the subject's next flashcard review
        due[subject] = min(due[subject], next_due) if subject in due else next_due
    correct = graded.filter(is_correct=True).count()
    return SessionSummary(
        answered=attempts.count(), graded=graded.count(), correct=correct,
        accuracy=correct / graded.count() if graded.count() else None,
        subjects=[SubjectResult(r["subject"], r["n"], r["ok"], due.get(r["subject"])) for r in rows],
    )


def end_session(session: StudySession, now: datetime | None = None) -> SessionSummary:
    if session.ended_at is None:
        session.ended_at = now or timezone.now()
        session.save(update_fields=["ended_at"])
    return summarize(session)


# --- flashcard decks ---------------------------------------------------------------------------------
@dataclass
class DeckStats:
    exam: str
    edition: str
    title: str
    cards: int
    new: int  # never answered
    due: int  # cards whose review is due now (learning steps included)
    learning: int  # of those, in a learning step
    next_due: datetime | None  # the deck's next review, due or not
    in_learning: int = 0  # answered, still in learning steps (due or not)
    learned: int = 0  # out of the learning steps (FSRS review state)
    in_revision: bool = False  # its teacher moved it back to draft to revise it (ExamEdition.in_revision)


def decks(user, brand_id: int | None = None, now: datetime | None = None) -> list[DeckStats]:
    """The flashcard decks the user can study, with what's waiting in each (the Flashcards section); on a brand's
    host, that brand's decks."""
    now = now or timezone.now()
    visible = (Question.objects.visible_to(user).in_brand(brand_id)
               .filter(edition__exam__item_type=ItemType.FLASHCARD, annulled=False))
    answered = QuestionRecord.objects.filter(user=user, times_seen__gt=0).values("question")
    totals = {row["edition"]: row for row in visible.values("edition").order_by()
              .annotate(cards=Count("id"), new=Count("id", filter=~Q(pk__in=answered)))}
    cards = {row["question__edition"]: row for row in
             Card.objects.filter(user=user, suspended=False, question__in=visible.values("pk"))
             .values("question__edition").order_by()
             .annotate(n_due=Count("id", filter=Q(due__lte=now)),  # not "due": that would shadow the field
                       n_learning=Count("id", filter=Q(due__lte=now, state__in=STEPPING)), next_due=Min("due"),
                       n_stepping=Count("id", filter=Q(state__in=STEPPING)),
                       n_learned=Count("id", filter=Q(state=Card.State.REVIEW)))}
    out = []
    for edition in ExamEdition.objects.filter(pk__in=totals).select_related("exam"):
        total, card = totals[edition.pk], cards.get(edition.pk, {})
        out.append(DeckStats(edition.exam_id, edition.edition, str(edition), total["cards"], total["new"],
                             card.get("n_due", 0), card.get("n_learning", 0), card.get("next_due"),
                             card.get("n_stepping", 0), card.get("n_learned", 0), edition.in_revision))
    return sorted(out, key=lambda d: d.title.lower())


# --- mastery -----------------------------------------------------------------------------------------
@dataclass
class SubjectMastery:
    subject_id: str
    attempts: int
    correct: int
    accuracy: float | None  # share of graded attempts answered correctly
    retrievability: float | None  # FSRS probability of recalling it now (mean over flashcards); None if never reviewed
    stability: float | None
    due: datetime | None


def mastery(user, now: datetime | None = None) -> dict[str, SubjectMastery]:
    """Per subject the user has practised: accuracy over graded attempts plus the FSRS memory state (the subject's
    card, or the mean over its flashcards' cards)."""
    now = now or timezone.now()
    scheduler = profile(user).scheduler()
    counts = (Attempt.objects.filter(user=user, subject__isnull=False, is_correct__isnull=False)
              .values("subject").annotate(n=Count("id"), ok=Count("id", filter=Q(is_correct=True))))
    reviewed: dict[str, list[Card]] = {}  # subject -> its card, or its flashcards' cards
    for card in Card.objects.filter(user=user, last_review__isnull=False).select_related("question__label"):
        subject = card.subject_id or getattr(getattr(card.question, "label", None), "subject_id", None)
        reviewed.setdefault(subject, []).append(card)
    out = {}
    for row in counts:
        cards = reviewed.get(row["subject"], [])
        mean = lambda values: sum(values) / len(values) if values else None  # noqa: E731
        out[row["subject"]] = SubjectMastery(
            subject_id=row["subject"], attempts=row["n"], correct=row["ok"],
            accuracy=row["ok"] / row["n"] if row["n"] else None,
            retrievability=mean([scheduler.get_card_retrievability(c.to_fsrs(), now) for c in cards]),
            stability=mean([c.stability for c in cards if c.stability is not None]),
            due=min((c.due for c in cards), default=None),
        )
    return out
