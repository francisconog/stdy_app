"""Study layer: grading, attempts, question records, FSRS (per subject for questions, per card for flashcards),
question picking, sessions, mastery."""
import uuid

from datetime import timedelta

from io import StringIO

import pytest
import fsrs
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db.models import ProtectedError
from django.utils import timezone

from content.models import AccessGrant, Exam, ExamEdition, ItemType, Label, License, Question
from study import services
from study.models import Attempt, Mode, QuestionRecord, ReviewLog, Card
from tests.local_data import POSCOMP_2026, require_data

pytestmark = pytest.mark.django_db
SUBJECT = "mat.log.proposicional"


@pytest.fixture
def content(settings, tmp_path):
    require_data(POSCOMP_2026)
    settings.MEDIA_ROOT = tmp_path / "media"
    call_command("import_ingest", "--exam", "poscomp", "--edition", "2026", stdout=StringIO())
    # pin the labels the tests rely on (Q13 and Q15 test propositional logic; Q9 is annulled)
    for n in (13, 15, 9):
        Label.objects.update_or_create(question=Question.objects.get(uid=f"poscomp-2026-{n:02d}"),
                                       defaults={"subject_id": SUBJECT, "labeled_by": "test"})
    return {n: Question.objects.get(uid=f"poscomp-2026-{n:02d}") for n in (9, 13, 15)}


@pytest.fixture
def owner():
    return get_user_model().objects.create_user("owner", role="admin")  # sees everything


@pytest.fixture
def friend():
    return get_user_model().objects.create_user("friend")  # a student: decks they have access to only


def wrong(q: Question) -> str:
    return next(a["letter"] for a in q.alternatives if a["letter"] != q.answer)


def test_grade(content):
    q13, q9 = content[13], content[9]
    assert services.grade(q13, q13.answer) is True
    assert services.grade(q13, q13.answer.lower()) is True
    assert services.grade(q13, wrong(q13)) is False
    assert services.grade(q9, "A") is None  # annulled
    assert services.grade(Question(kind="multiple_select", answer=["A", "C"]), ["c", "a"]) is True
    assert services.grade(Question(kind="numeric", answer=42), "42.0") is True
    assert services.grade(Question(kind="true_false_items", answer=[True, False]), [True, True]) is False


def right(user, q, now, rating=ReviewLog.Rating.GOOD, **kw):
    """Answer correctly and rate it (the two steps the UI does)."""
    attempt = services.record_attempt(user, q, q.answer, now=now, **kw)
    if attempt.counts_for_schedule:
        services.rate_attempt(attempt, rating)
    return attempt


def test_right_answer_waits_for_rating_then_reviews(content, owner):
    q = content[13]
    now = timezone.now()
    attempt = services.record_attempt(owner, q, q.answer, time_spent_ms=42_000, now=now)
    assert attempt.is_correct and attempt.subject_id == SUBJECT and attempt.counts_for_schedule
    record = QuestionRecord.objects.get(user=owner, question=q)
    assert (record.times_seen, record.times_correct, record.last_correct) == (1, 1, True)
    assert not Card.objects.filter(user=owner).exists()  # nothing scheduled until rated

    options = services.rating_options(attempt)
    assert list(options) == [fsrs.Rating.Again, fsrs.Rating.Hard, fsrs.Rating.Good, fsrs.Rating.Easy]
    assert options[fsrs.Rating.Again] < options[fsrs.Rating.Hard] < options[fsrs.Rating.Good] < options[fsrs.Rating.Easy]
    assert options[fsrs.Rating.Again] - now < timedelta(days=1)  # not rounded up to a whole day

    services.rate_attempt(attempt, fsrs.Rating.Good)
    card = Card.objects.get(user=owner, subject_id=SUBJECT)
    assert card.state == Card.State.REVIEW  # no minute-scale learning steps for subjects
    assert card.due == options[fsrs.Rating.Good]  # the preview is what gets applied (no fuzzing)
    log = ReviewLog.objects.get(attempt=attempt)
    assert (log.rating, log.state_before, log.review_duration_ms) == (ReviewLog.Rating.GOOD, Card.State.LEARNING, 42_000)
    assert services.rating_options(attempt) == {}


def test_rating_rules(content, owner):
    q13 = content[13]
    now = timezone.now()
    ok = services.record_attempt(owner, q13, q13.answer, now=now)
    services.rate_attempt(ok, fsrs.Rating.Easy)
    with pytest.raises(services.StudyError, match="already rated"):
        services.rate_attempt(ok, fsrs.Rating.Good)

    # a wrong answer also waits for a rating, and may be rated anything (misread it, or it was easy after all)
    later = now + timedelta(days=3)
    bad = services.record_attempt(owner, q13, wrong(q13), now=later)
    assert not ReviewLog.objects.filter(attempt=bad).exists() and len(services.rating_options(bad)) == 4
    services.rate_attempt(bad, fsrs.Rating.Good)
    assert ReviewLog.objects.get(attempt=bad).rating == ReviewLog.Rating.GOOD
    assert Card.objects.get(user=owner).lapses == 0


def test_same_question_within_24h_does_not_move_the_schedule(content, owner):
    q = content[13]
    now = timezone.now()
    right(owner, q, now)
    reps = Card.objects.get(user=owner).reps
    again = services.record_attempt(owner, q, q.answer, now=now + timedelta(hours=2))  # saw the answer 2 h ago
    assert again.counts_for_schedule is False and services.rating_options(again) == {}
    with pytest.raises(services.StudyError, match="previous 24 h"):
        services.rate_attempt(again, fsrs.Rating.Good)
    wrong_again = services.record_attempt(owner, q, wrong(q), now=now + timedelta(hours=3))
    assert wrong_again.counts_for_schedule is False
    assert Card.objects.get(user=owner).reps == reps  # recorded, but no review
    assert QuestionRecord.objects.get(user=owner, question=q).times_seen == 3  # still in the statistics
    # the window runs from the latest answer of the question (+3 h), so +25 h is still inside it
    assert not services.record_attempt(owner, q, q.answer, now=now + timedelta(hours=25)).counts_for_schedule
    assert services.record_attempt(owner, q, q.answer, now=now + timedelta(hours=50)).counts_for_schedule


def test_wrong_answer_shortens_interval_and_counts_lapse(content, owner):
    q13, q15 = content[13], content[15]
    t0 = timezone.now()
    right(owner, q13, t0)
    first_due = Card.objects.get(user=owner).due

    # reviewed again when due, answered right: the interval grows
    right(owner, q15, first_due)
    card = Card.objects.get(user=owner)
    assert card.due - first_due > first_due - t0

    # then wrong: Again, a lapse, and a much shorter interval
    t2, interval_before = card.due, card.due - first_due
    services.record_attempt(owner, q13, wrong(q13), now=t2, rating=fsrs.Rating.Again)
    card.refresh_from_db()
    assert card.lapses == 1 and card.reps == 3
    assert card.due - t2 < interval_before / 2
    assert ReviewLog.objects.filter(user=owner).order_by("reviewed_at").last().rating == ReviewLog.Rating.AGAIN


def test_history_changes_the_offered_intervals(content, owner):
    """Same rating, different history: a subject answered right repeatedly gets longer intervals."""
    q13, q15 = content[13], content[15]
    t = timezone.now()
    right(owner, q13, t)
    due = Card.objects.get(user=owner).due
    right(owner, q15, due)
    steady = Card.objects.get(user=owner)
    strong = services.preview(owner, steady.subject, [fsrs.Rating.Good], steady.due)[fsrs.Rating.Good] - steady.due

    other = get_user_model().objects.create_user("other", role="admin")
    services.record_attempt(other, q13, wrong(q13), now=t, rating=fsrs.Rating.Again)
    due = Card.objects.get(user=other).due
    services.record_attempt(other, q15, wrong(q15), now=due, rating=fsrs.Rating.Again)
    shaky = Card.objects.get(user=other)
    weak = services.preview(other, shaky.subject, [fsrs.Rating.Good], shaky.due)[fsrs.Rating.Good] - shaky.due
    assert strong > weak


def test_ungradable_attempts(content, owner):
    q9 = content[9]
    a9 = services.record_attempt(owner, q9, "A")  # annulled: recorded, but no FSRS review
    assert a9.is_correct is None and not a9.counts_for_schedule
    assert QuestionRecord.objects.get(user=owner, question=q9).times_seen == 1
    assert not Card.objects.filter(user=owner).exists()


def test_repeat_queue_is_chosen_by_the_user(content, owner):
    q13 = content[13]
    now = timezone.now()
    queued = lambda: QuestionRecord.objects.get(user=owner, question=q13).repeat_requested_at  # noqa: E731
    bad = services.record_attempt(owner, q13, wrong(q13), now=now)
    assert queued() is None  # never automatic
    services.rate_attempt(bad, fsrs.Rating.Again)  # "Repeat soon"
    assert queued() == now

    # back from the queue a few minutes later: it counts (despite the 24 h rule) and offers the ratings
    back = services.record_attempt(owner, q13, q13.answer, now=now + timedelta(minutes=10))
    assert back.counts_for_schedule and len(services.rating_options(back)) == 4
    assert queued() is None  # a right answer takes it out...
    services.rate_attempt(back, fsrs.Rating.Again)
    assert queued() is not None  # ...unless rated Repeat soon again
    services.rate_attempt(services.record_attempt(owner, q13, q13.answer, now=now + timedelta(minutes=20)),
                          fsrs.Rating.Good)
    assert queued() is None
    assert Card.objects.get(user=owner).reps == 3

    # without the queue, the same question within 24 h doesn't count; a right answer still clears a manual toggle
    assert not services.record_attempt(owner, q13, q13.answer, now=now + timedelta(minutes=30)).counts_for_schedule
    services.set_repeat(owner, q13, True, now=now + timedelta(minutes=31))
    assert queued() is not None
    services.record_attempt(owner, q13, wrong(q13), now=now + timedelta(minutes=40))
    assert queued() is not None  # wrong and not rated: stays


def test_due_subjects(content, owner):
    q = content[13]
    now = timezone.now()
    right(owner, q, now)
    assert not services.due_subjects(owner, now=now).exists()
    due = Card.objects.get(user=owner).due
    assert [c.subject_id for c in services.due_subjects(owner, now=due)] == [SUBJECT]


def test_next_question_prefers_unseen_and_respects_cooldown(content, owner):
    q13, q15 = content[13], content[15]
    subject = q13.label.subject
    now = timezone.now()
    right(owner, q13, now)
    assert services.next_question(owner, subject, now=now) == q15  # unseen first; annulled Q9 never picked

    services.record_attempt(owner, q15, q15.answer, now=now + timedelta(days=1))
    later = now + timedelta(days=2)
    assert services.next_question(owner, subject, now=later) == q13  # both in cool-down: least recent
    services.record_attempt(owner, q13, q13.answer, now=later)
    assert services.next_question(owner, subject, now=now + timedelta(days=40)) == q15  # out of cool-down


def test_next_question_respects_licensing(content, friend):
    subject = content[13].label.subject
    assert services.next_question(friend, subject) is None  # 2026 is private: owner only
    Question.objects.filter(pk=content[15].pk).update(license=License.OWNED)
    assert services.next_question(friend, subject) is None  # shareable, but no access to the deck
    AccessGrant.objects.create(user=friend, edition=content[15].edition)
    assert services.next_question(friend, subject) == content[15]


def test_mastery(content, owner):
    q13, q15 = content[13], content[15]
    now = timezone.now()
    right(owner, q13, now)
    services.record_attempt(owner, q15, wrong(q15), now=now + timedelta(days=1))
    m = services.mastery(owner, now=now + timedelta(days=2))[SUBJECT]
    assert (m.attempts, m.correct, m.accuracy) == (2, 1, 0.5)
    assert 0 < m.retrievability <= 1 and m.due is not None


def test_attempt_history_is_protected(content, owner):
    q = content[13]
    services.record_attempt(owner, q, q.answer)
    with pytest.raises(ProtectedError):
        q.delete()
    assert Attempt.objects.filter(user=owner, mode=Mode.PRACTICE).count() == 1


def test_study_session_order_skip_and_summary(content, owner):
    q13, q15 = content[13], content[15]
    session = services.start_session(owner, {"exam": "poscomp", "edition": "2026", "subject": SUBJECT, "junk": 1})
    assert session.settings["filters"] == {"exam": "poscomp", "edition": "2026", "subject": SUBJECT}
    assert set(services.session_scope(session)) == {q13, q15}  # annulled Q9 excluded

    t = timezone.now()
    first = services.next_in_session(session, now=t)
    assert first.reason == "new" and first.question in (q13, q15)
    services.record_attempt(owner, first.question, wrong(first.question), session=session, now=t,
                            rating=fsrs.Rating.Again)  # "Repeat soon"

    second = services.next_in_session(session, now=t)  # the repeat waits for 3 other questions
    other = q15 if first.question == q13 else q13
    assert (second.question, second.reason) == (other, "new")
    services.skip(session, other)
    assert services.next_in_session(session, now=t).question is None  # repeat needs 3 other questions first

    summary = services.end_session(session, now=t)
    assert (summary.answered, summary.correct, summary.accuracy) == (1, 0, 0.0)
    assert summary.subjects[0].subject_id == SUBJECT and summary.subjects[0].due is not None
    assert session.ended_at is not None


def test_session_serves_due_subjects_with_unseen_questions_first(content, owner):
    q13, q15 = content[13], content[15]
    t0 = timezone.now()
    right(owner, q13, t0)
    due = Card.objects.get(user=owner).due
    session = services.start_session(owner, {"exam": "poscomp", "edition": "2026"})
    picked = services.next_in_session(session, now=due)
    assert (picked.question, picked.reason) == (q15, "due")  # the due subject, with its unseen question


def test_many_reviews_in_a_day_get_distinct_sub_day_intervals(content, owner):
    """Regression: a subject answered over and over in one sitting (e.g. flashcards of one deck section) has a
    stability of hours; rounding every option up to a whole day made Hard/Good/Easy all read "1 d"."""
    subject = content[13].label.subject
    t = timezone.now()
    for i, rating in enumerate([1, 2, 1, 3, 3, 4, 4, 1]):  # a real sitting: 8 reviews in 15 minutes
        services.review(owner, subject, rating, now=t + timedelta(minutes=2 * i))
    card = Card.objects.get(user=owner)
    assert card.stability < 1
    now = t + timedelta(minutes=16)
    options = services.preview(owner, subject, services.RATINGS, now)
    gaps = [options[r] - now for r in services.RATINGS]
    assert gaps == sorted(gaps) and len(set(gaps)) == 4  # all different
    assert gaps[0] < timedelta(days=1) and gaps[0] >= timedelta(minutes=10)
    assert all(g.seconds % 60 == 0 for g in gaps)  # whole minutes



# --- flashcards: one card each, Anki-like steps ---------------------------------------------------------
@pytest.fixture
def deck(content):
    """Six true/false flashcards (A Certo / B Errado) on the same subject as the questions."""
    exam = Exam.objects.create(slug="deck", title="Deck", language="pt", item_type=ItemType.FLASHCARD)
    edition = ExamEdition.objects.create(exam=exam, edition="1")
    cards = []
    for n in range(1, 7):
        q = Question.objects.create(uid=f"deck-1-{n:02d}", edition=edition, number=n, stem=f"Statement {n}",
                                    alternatives=[{"letter": "A", "text": "Certo"}, {"letter": "B", "text": "Errado"}],
                                    answer="A")
        Label.objects.create(question=q, subject_id=SUBJECT, labeled_by="test")
        cards.append(Question.objects.get(pk=q.pk))
    return cards


def test_flashcard_has_its_own_card_with_learning_steps(deck, owner):
    card = deck[0]
    t = timezone.now()
    first = services.record_attempt(owner, card, "A", now=t)
    assert first.counts_for_schedule and services.target_of(card) == card
    options = services.rating_options(first)
    gaps = {r.name: options[r] - t for r in options}
    assert (gaps["Again"], gaps["Good"]) == (timedelta(minutes=1), timedelta(minutes=10))  # Anki's steps
    assert timedelta(minutes=1) < gaps["Hard"] < timedelta(minutes=10) and gaps["Easy"] > timedelta(days=1)

    services.rate_attempt(first, fsrs.Rating.Good)
    c = Card.objects.get(user=owner)
    assert (c.question, c.subject, c.state, c.due) == (card, None, Card.State.LEARNING, t + timedelta(minutes=10))
    assert not Card.objects.filter(user=owner, subject__isnull=False).exists()  # the subject isn't touched

    # back 10 minutes later: same card, same day, and it counts (no 24 h rule for flashcards)
    again = services.record_attempt(owner, card, "A", now=t + timedelta(minutes=10))
    assert again.counts_for_schedule
    services.rate_attempt(again, fsrs.Rating.Good)
    c.refresh_from_db()
    assert c.state == Card.State.REVIEW and c.due - (t + timedelta(minutes=10)) >= timedelta(days=1)

    # a lapse: relearning step of 10 minutes, and no repeat queue (the card comes back on its own)
    later = c.due
    lapse = services.record_attempt(owner, card, "B", now=later, rating=fsrs.Rating.Again)
    c.refresh_from_db()
    assert (c.state, c.lapses, c.due) == (Card.State.RELEARNING, 1, later + timedelta(minutes=10))
    assert QuestionRecord.objects.get(user=owner, question=card).repeat_requested_at is None
    assert lapse.review.card == c


def test_session_serves_flashcard_steps_and_learns_ahead(deck, owner):
    session = services.start_session(owner, {"exam": "deck"})
    t = timezone.now()
    first = services.next_in_session(session, now=t)
    assert (first.question, first.reason) == (deck[0], "new")  # deck order
    services.record_attempt(owner, deck[0], "A", session=session, now=t, rating=fsrs.Rating.Good)  # due in 10 min
    assert services.next_in_session(session, now=t).question == deck[1]  # not due yet: the next new card
    assert services.next_in_session(session, now=t + timedelta(minutes=10)).reason == "learning"

    for card in deck[1:]:  # answer every other card: Easy graduates them for days
        services.record_attempt(owner, card, "A", session=session, now=t, rating=fsrs.Rating.Easy)
    ahead = services.next_in_session(session, now=t + timedelta(minutes=1))  # nothing else: learn ahead
    assert (ahead.question, ahead.reason) == (deck[0], "learning")
    services.record_attempt(owner, deck[0], "A", session=session, now=t + timedelta(minutes=1),
                            rating=fsrs.Rating.Easy)
    assert services.next_in_session(session, now=t + timedelta(minutes=2)).question is None  # done for now


def test_a_session_picks_items_ahead_none_twice(deck, owner):
    session = services.start_session(owner, {"exam": "deck"})
    t = timezone.now()
    picks = services.ahead_in_session(session, 3, now=t)
    assert [p.question for p in picks] == deck[:3] and {p.reason for p in picks} == {"new"}
    assert picks[0].question == services.next_in_session(session, now=t).question
    assert len(services.ahead_in_session(session, 10, now=t)) == len(deck)  # no more than there is


def test_an_answer_sent_late_counts_once_as_of_when_it_was_given(deck, owner):
    """The device's outbox: an id per answer (a retry never counts twice) and the time it was given."""
    card, t = deck[0], timezone.now()
    given = t - timedelta(minutes=30)
    sent = services.record_once(owner, card, "A", client_id=uuid.uuid4(), now=given)
    first = services.record_once(owner, card, "A", client_id=(answer_id := uuid.uuid4()), now=given,
                                 rating=fsrs.Rating.Good)
    again = services.record_once(owner, card, "A", client_id=answer_id, now=t, rating=fsrs.Rating.Easy)
    assert again == first and Attempt.objects.filter(user=owner, question=card).count() == 2
    log = ReviewLog.objects.get(attempt=first)
    assert (log.rating, log.reviewed_at) == (fsrs.Rating.Good, given)  # as of then, the retry's rating ignored
    # an answer sent and its response lost, then rated without the connection: the retry brings the rating
    assert not services.is_rated(sent)
    services.record_once(owner, card, "A", client_id=sent.client_id, now=t, rating=fsrs.Rating.Good)
    assert services.is_rated(sent)
    with pytest.raises(services.StudyError):  # an id is one answer to one question
        services.record_once(owner, deck[1], "A", client_id=answer_id, now=t)

    # an older answer arriving after a newer one: the record keeps the newer, the card isn't reviewed backwards
    other = deck[2]
    services.record_attempt(owner, other, "A", now=t, rating=fsrs.Rating.Good)
    late = services.record_once(owner, other, "B", client_id=uuid.uuid4(), now=t - timedelta(hours=1),
                                rating=fsrs.Rating.Again)
    record = QuestionRecord.objects.get(user=owner, question=other)
    assert (record.last_seen_at, record.last_correct, record.times_seen) == (t, True, 2)
    assert record.first_seen_at == t - timedelta(hours=1)
    assert ReviewLog.objects.get(attempt=late).reviewed_at == t


def test_every_fourth_item_is_new_while_reviews_are_due(deck, owner):
    t0 = timezone.now()
    for card in deck[:4]:
        services.record_attempt(owner, card, "A", now=t0, rating=fsrs.Rating.Easy)  # reviews due in days
    now = t0 + timedelta(days=60)
    session = services.start_session(owner, {"exam": "deck"})
    reasons = []
    for i in range(5):
        picked = services.next_in_session(session, now=now + timedelta(minutes=i))
        reasons.append(picked.reason)
        services.record_attempt(owner, picked.question, "A", session=session, now=now + timedelta(minutes=i),
                                rating=fsrs.Rating.Good if picked.reason == "due" else fsrs.Rating.Easy)
    assert reasons == ["due", "due", "due", "new", "due"]


def test_flashcards_and_questions_keep_separate_schedules(deck, content, owner):
    t = timezone.now()
    right(owner, content[13], t)  # a question: reviews the subject
    services.record_attempt(owner, deck[0], "A", now=t, rating=fsrs.Rating.Good)  # a flashcard: its own card
    assert Card.objects.filter(user=owner, subject_id=SUBJECT).get().reps == 1
    assert Card.objects.filter(user=owner, question=deck[0]).get().reps == 1
    # mastery of the subject mixes both memories; the summary's next review is the earliest of them
    m = services.mastery(owner, now=t + timedelta(minutes=5))[SUBJECT]
    assert m.attempts == 2 and m.due == t + timedelta(minutes=10)


def test_reset_study_data_keeps_own_explanations(content, owner, friend):
    q13, q15 = content[13], content[15]
    t = timezone.now()
    session = services.start_session(owner, {})
    right(owner, q13, t, session=session)
    services.record_attempt(owner, q15, wrong(q15), now=t, rating=fsrs.Rating.Again)  # queued
    services.set_explanation(owner, q15, "my way")
    services.set_explanation(friend, q13, "theirs")
    call_command("reset_study_data", "--user", "owner", "--yes", stdout=StringIO())
    assert not Attempt.objects.filter(user=owner).exists() and not Card.objects.filter(user=owner).exists()
    assert not ReviewLog.objects.filter(user=owner).exists() and not owner.study_sessions.exists()
    record = QuestionRecord.objects.get(user=owner)  # only the one with an explanation is left
    assert (record.question, record.explanation, record.times_seen, record.repeat_requested_at) == (q15, "my way", 0, None)
    assert QuestionRecord.objects.get(user=friend).explanation == "theirs"  # other users untouched
