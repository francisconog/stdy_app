"""Per-user study data. Every table has a user foreign key.

Scheduling is FSRS on `Card`s, decided by the item type (content.models.ItemType), never by the user:
- exam questions are scheduled per **subject**: a card tracks how well a user knows a taxonomy subject, and a
  review happens by answering any question of it. `QuestionRecord` keeps the per-question history so recently
  seen questions aren't repeated too soon;
- flashcards are scheduled per **card**: each one has its own card, with Anki-like short learning steps.
All the logic lives in `study/services.py`.
"""
from datetime import timedelta

import fsrs
from django.conf import settings
from django.db import models

from content.models import ExamEdition, Question, Subject


class Mode(models.TextChoices):
    PRACTICE = "practice", "Practice (browsing questions)"
    STUDY = "study", "Study session (repeat queue, due subjects, new questions)"
    REVIEW = "review", "Review session (FSRS-scheduled subjects only)"
    MOCK_EXAM = "mock_exam", "Mock exam (a whole edition, timed)"


MIN_INTERVAL = timedelta(minutes=10)
FLASHCARD_LEARNING_STEPS = (timedelta(minutes=1), timedelta(minutes=10))  # Anki's defaults
FLASHCARD_RELEARNING_STEPS = (timedelta(minutes=10),)
# FSRS's defaults, except Easy on a new flashcard: a first stability of 3 days instead of 8.3 (weight w[3]), so a
# new card answered Easy comes back in 3 days, close to what Anki shows, not 8. Fitted parameters replace these.
FLASHCARD_DEFAULT_PARAMETERS = (*fsrs.scheduler.DEFAULT_PARAMETERS[:3], 3.0, *fsrs.scheduler.DEFAULT_PARAMETERS[4:])


class Scheduler(fsrs.Scheduler):
    """py-fsrs, but intervals aren't rounded up to whole days. A subject reviewed several times in a day (one
    question after another) can have a stability of a few hours; rounding every option to "1 day" hid that and
    made Hard/Good/Easy look the same. Intervals are rounded to the minute, at least MIN_INTERVAL."""

    def _next_interval(self, *, stability: float) -> float:  # days; py-fsrs only passes it to timedelta(days=)
        days = (stability / self._FACTOR) * ((self.desired_retention ** (1 / self._DECAY)) - 1)
        minutes = max(round(float(days) * 24 * 60), MIN_INTERVAL // timedelta(minutes=1))
        return min(minutes / (24 * 60), self.maximum_interval)


class FsrsProfile(models.Model):
    """FSRS settings per user. `parameters` starts as the library defaults and can later be fitted to the
    user's own review history (fsrs Optimizer on ReviewLog)."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="fsrs_profile")
    parameters = models.JSONField(null=True, blank=True, help_text="21 FSRS weights; null = library defaults.")
    desired_retention = models.FloatField(default=0.9, help_text="Target probability of answering correctly.")
    maximum_interval_days = models.PositiveIntegerField(default=365)
    optimized_at = models.DateTimeField(null=True, blank=True)

    def scheduler(self, flashcard: bool = False) -> fsrs.Scheduler:
        # Subjects: no fixed learning/relearning steps; intervals follow stability, even when it's under a day.
        # Flashcards: Anki's short steps (1 min, 10 min; 10 min after a lapse), then the same; Easy on a new card:
        # 3 days (FLASHCARD_DEFAULT_PARAMETERS).
        # No fuzzing: the intervals previewed on the rating buttons must be the ones applied.
        parameters = self.parameters or (FLASHCARD_DEFAULT_PARAMETERS if flashcard else None)
        kwargs = {"parameters": parameters} if parameters else {}
        return Scheduler(**kwargs, desired_retention=self.desired_retention,
                         learning_steps=FLASHCARD_LEARNING_STEPS if flashcard else (),
                         relearning_steps=FLASHCARD_RELEARNING_STEPS if flashcard else (),
                         maximum_interval=self.maximum_interval_days, enable_fuzzing=False)


class StudySession(models.Model):
    """A sitting: a review session, a mock exam, or a practice run. Optional grouping for attempts."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="study_sessions")
    mode = models.CharField(max_length=20, choices=Mode.choices)
    edition = models.ForeignKey(ExamEdition, on_delete=models.SET_NULL, null=True, blank=True,
                                help_text="The edition of a mock exam.")
    started_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    settings = models.JSONField(default=dict, blank=True, help_text="Filters/options the session was started with.")

    class Meta:
        indexes = [models.Index(fields=["user", "-started_at"])]


class Attempt(models.Model):
    """One answer to one question. Never updated or deleted: the source of truth for stats and mastery."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="attempts")
    question = models.ForeignKey(Question, on_delete=models.PROTECT, related_name="attempts")
    session = models.ForeignKey(StudySession, on_delete=models.SET_NULL, null=True, blank=True, related_name="attempts")
    mode = models.CharField(max_length=20, choices=Mode.choices, default=Mode.PRACTICE)
    response = models.JSONField(null=True, blank=True, help_text="Shape follows question.kind: 'B', ['A','C'], 42.")
    is_correct = models.BooleanField(null=True, help_text="Null when it can't be graded (annulled, open).")
    time_spent_ms = models.PositiveIntegerField(null=True, blank=True)
    subject = models.ForeignKey(Subject, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                                help_text="The question's subject when answered (labels may change later).")
    counts_for_schedule = models.BooleanField(
        default=False, help_text="Whether this answer may review the subject's FSRS card: gradable, labeled, and "
                                 "the same question wasn't answered in the previous 24 h (a remembered answer "
                                 "isn't learning).")
    created_at = models.DateTimeField(auto_now_add=True)
    client_id = models.UUIDField(
        null=True, blank=True, editable=False,
        help_text="The id the device gave the answer: a retry with the same id returns this answer instead of "
                  "recording a second one (services.record_once).")

    class Meta:
        indexes = [models.Index(fields=["user", "question"]), models.Index(fields=["user", "-created_at"]),
                   models.Index(fields=["user", "subject"])]
        constraints = [models.UniqueConstraint(fields=["user", "client_id"], condition=models.Q(client_id__isnull=False),
                                               name="attempt_once_per_client_id")]


class QuestionRecord(models.Model):
    """Per user × question summary, kept in step with Attempt: what was seen, when, and how it went."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="question_records")
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="records")
    times_seen = models.PositiveIntegerField(default=0)
    times_correct = models.PositiveIntegerField(default=0)
    first_seen_at = models.DateTimeField(null=True, blank=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    last_correct = models.BooleanField(null=True)
    flagged = models.BooleanField(default=False, help_text="The user marked it (doubt, error, revisit).")
    repeat_requested_at = models.DateTimeField(
        null=True, blank=True, help_text="In the user's repeat queue since then (set by the user, never "
                                         "automatically); cleared by a later correct answer.")
    explanation = models.TextField(
        blank=True, default="", help_text="The user's own explanation (Markdown + LaTeX): shown to them instead of "
                                          "the question's default explanation. Empty = use the default.")
    explanation_updated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "question"], name="unique_user_question_record")]
        indexes = [models.Index(fields=["user", "last_seen_at"])]


class Card(models.Model):
    """FSRS memory state for one user of either a subject (exam questions) or a single flashcard; one row per
    thing the user has been reviewed on."""

    class State(models.IntegerChoices):
        LEARNING = fsrs.State.Learning.value
        REVIEW = fsrs.State.Review.value
        RELEARNING = fsrs.State.Relearning.value

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="cards")
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT, null=True, blank=True, related_name="cards",
                                help_text="The subject reviewed by its exam questions (null for a flashcard's card).")
    question = models.ForeignKey(Question, on_delete=models.PROTECT, null=True, blank=True, related_name="cards",
                                 help_text="The flashcard this card schedules (null for a subject's card).")
    state = models.PositiveSmallIntegerField(choices=State.choices, default=State.LEARNING)
    step = models.PositiveSmallIntegerField(null=True, blank=True)
    stability = models.FloatField(null=True, blank=True, help_text="Days until recall probability drops to 90%.")
    difficulty = models.FloatField(null=True, blank=True, help_text="1 (easy) to 10 (hard).")
    due = models.DateTimeField()
    last_review = models.DateTimeField(null=True, blank=True)
    reps = models.PositiveIntegerField(default=0)
    lapses = models.PositiveIntegerField(default=0, help_text="Times answered wrong after being learned.")
    suspended = models.BooleanField(default=False, help_text="Excluded from review sessions.")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(subject__isnull=True) ^ models.Q(question__isnull=True),
                                   name="card_is_subject_xor_flashcard"),
            models.UniqueConstraint(fields=["user", "subject"], condition=models.Q(subject__isnull=False),
                                    name="unique_user_subject_card"),
            models.UniqueConstraint(fields=["user", "question"], condition=models.Q(question__isnull=False),
                                    name="unique_user_flashcard_card"),
        ]
        indexes = [models.Index(fields=["user", "due"])]

    @property
    def is_flashcard(self) -> bool:
        return self.question_id is not None

    def to_fsrs(self) -> fsrs.Card:
        return fsrs.Card(card_id=self.pk, state=fsrs.State(self.state), step=self.step, stability=self.stability,
                         difficulty=self.difficulty, due=self.due, last_review=self.last_review)

    def update_from(self, card: fsrs.Card) -> None:
        self.state, self.step = card.state.value, card.step
        self.stability, self.difficulty = card.stability, card.difficulty
        self.due, self.last_review = card.due, card.last_review


class ReviewLog(models.Model):
    """One FSRS review of a card: the rating and the resulting state. Input for fitting the user's
    FSRS parameters later; never updated."""

    class Rating(models.IntegerChoices):
        AGAIN = fsrs.Rating.Again.value
        HARD = fsrs.Rating.Hard.value
        GOOD = fsrs.Rating.Good.value
        EASY = fsrs.Rating.Easy.value

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="review_logs")
    card = models.ForeignKey(Card, on_delete=models.CASCADE, related_name="logs")
    attempt = models.OneToOneField(Attempt, on_delete=models.SET_NULL, null=True, blank=True, related_name="review")
    rating = models.PositiveSmallIntegerField(choices=Rating.choices)
    reviewed_at = models.DateTimeField()
    review_duration_ms = models.PositiveIntegerField(null=True, blank=True)
    state_before = models.PositiveSmallIntegerField(choices=Card.State.choices)
    stability_after = models.FloatField(null=True)
    difficulty_after = models.FloatField(null=True)
    due_after = models.DateTimeField()

    class Meta:
        indexes = [models.Index(fields=["user", "reviewed_at"]), models.Index(fields=["card", "reviewed_at"])]

    @property
    def interval(self) -> timedelta:
        return self.due_after - self.reviewed_at
