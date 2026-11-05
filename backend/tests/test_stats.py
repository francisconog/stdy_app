"""The home page: today, activity in the user's days, streaks, forecast, weak spots, progress per subject."""
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.contrib.auth import get_user_model
from django.test import Client

from accounts.models import Profile, TargetExam
from study import services, stats
from study.models import Attempt
from tests.test_study import SUBJECT, content, right, wrong  # noqa: F401 (fixture)

pytestmark = pytest.mark.django_db
FORTALEZA = ZoneInfo("America/Fortaleza")  # UTC-3


@pytest.fixture
def user():
    u = get_user_model().objects.create_user("owner", role="admin")  # sees everything
    Profile.objects.create(user=u, time_zone="America/Fortaleza", daily_goal=20)
    return u


def at(day: int, hour: int) -> datetime:
    return datetime(2026, 11, day, hour, tzinfo=FORTALEZA).astimezone(UTC)  # FSRS wants UTC


def test_streaks():
    d = date(2026, 11, 5)
    assert stats.streaks([], d) == (0, 0)
    assert stats.streaks([d, d - timedelta(1), d - timedelta(2), d - timedelta(5)], d) == (3, 3)
    assert stats.streaks([d - timedelta(1), d - timedelta(2)], d) == (2, 2)  # today isn't over yet
    assert stats.streaks([d - timedelta(2)], d) == (0, 1)
    assert stats.streaks([d - timedelta(10), d - timedelta(9), d - timedelta(8), d], d) == (1, 3)


def test_home_counts_days_in_the_users_time_zone(content, user):
    q13 = content[13]
    # 22:00 in Fortaleza is already the 4th in UTC: it must count on the 3rd, with the 10:00 answer
    right(user, q13, at(3, 10), time_spent_ms=60_000)
    services.record_attempt(user, content[15], wrong(content[15]), now=at(3, 22), time_spent_ms=3_600_000)
    services.record_attempt(user, q13, q13.answer, now=at(4, 9))
    h = stats.home(user, now=at(5, 8))
    assert h.activity["today"] == date(2026, 11, 5)
    assert [(d["date"], d["answers"], d["correct"]) for d in h.activity["days"]] == [
        (date(2026, 11, 3), 2, 1), (date(2026, 11, 4), 1, 1)]
    assert (h.activity["streak"], h.activity["longest_streak"]) == (2, 2)
    assert (h.week.answers, h.week.correct, h.week.minutes) == (3, 2, 6)  # 1 min + the 1 h answer capped at 5
    assert h.today["answered"] == 0 and h.today["daily_goal"] == 20
    # the subject was rated Good on the 3rd: its next review is within the 7 days shown
    assert sum(f["subjects"] for f in h.forecast) == 1
    assert h.next_exam is None


def test_next_exam_and_weak_spots(content, user):
    TargetExam.objects.create(user=user, name="POSCOMP", exam_id="poscomp", date=date(2026, 9, 1))  # past
    TargetExam.objects.create(user=user, name="POSCOMP 2027", date=date(2027, 9, 20), position=1)
    for i in range(5):
        services.record_attempt(user, content[15], wrong(content[15]), now=at(1, 8 + i))
    services.record_attempt(user, content[13], content[13].answer, now=at(1, 14))
    h = stats.home(user, now=at(5, 8))
    assert h.next_exam == {"name": "POSCOMP 2027", "exam": None, "date": date(2027, 9, 20), "days": 319}
    assert h.weak == [{"subject_id": SUBJECT, "item_type": "question", "answers": 6, "correct": 1}]


def test_progress_per_subject(content, user):
    right(user, content[13], at(3, 10))
    rows = {r["subject_id"]: r for r in stats.progress(user, now=at(4, 10))}
    row = rows[SUBJECT]
    assert (row["seen"], row["answers"], row["correct"]) == (1, 1, 1)
    assert row["questions"] >= 2 and 0 < row["retrievability"] <= 1 and row["due"] is not None
    assert stats.progress(user, exam="gre_math") == []  # another exam: nothing of this one


def test_endpoints(content, user):
    c = Client()
    c.force_login(user)
    home = c.get("/api/study/home").json()
    assert home["today"]["daily_goal"] == 20 and len(home["forecast"]) == 7
    assert home["activity"]["today"] == datetime.now(FORTALEZA).date().isoformat()
    assert any(r["subject_id"] == SUBJECT for r in c.get("/api/study/progress?exam=poscomp").json())
    assert Attempt.objects.count() == 0
    assert Client().get("/api/study/home").status_code == 401
