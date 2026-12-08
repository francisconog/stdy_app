"""Query budgets for the study loop: every card a student studies costs `next` + the question + the answer + the
rating. These requests run all day, so a change that adds queries to them (an N+1 in particular: queries that
grow with the deck) should be a deliberate one. Raise a budget only after checking the new queries are needed."""
import json

from io import StringIO

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext

from tests.local_data import POSCOMP_2026, require_data

pytestmark = pytest.mark.django_db
PASSWORD = "pw-test-123456"

# queries per request as measured on Postgres with the poscomp 2026 deck (next 13, with 3 items ahead 40, question
# 11-12, answer 19-22, rating 24; session and user lookups and savepoints included), plus a little headroom for
# harmless changes
BUDGET = {"next": 15, "next_ahead": 44, "question": 14, "answer": 24, "rating": 26}


@pytest.fixture
def student(settings, tmp_path):
    require_data(POSCOMP_2026)
    settings.MEDIA_ROOT = tmp_path / "media"
    call_command("import_ingest", "--exam", "poscomp", "--edition", "2026", stdout=StringIO())
    get_user_model().objects.create_user("owner", password=PASSWORD, role="admin")
    client = Client(enforce_csrf_checks=True)
    client.get("/api/auth/csrf")
    r = client.post("/api/auth/login", json.dumps({"username": "owner", "password": PASSWORD}),
                    content_type="application/json", HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
    assert r.status_code == 200, r.content
    return client


def post(client: Client, url: str, data: dict | None = None):
    return client.post(url, json.dumps(data or {}), content_type="application/json",
                       HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)


def counted(request):
    with CaptureQueriesContext(connection) as ctx:
        response = request()
    assert response.status_code < 300, response.content
    return response.json(), len(ctx.captured_queries)


def study_one_card(client: Client, sid: int, ahead: int = 0) -> dict[str, int]:
    """What the study page does for one card, with the queries each request took. The page asks for items ahead
    every few cards (when it holds few): that `next` costs about one pick per item."""
    nxt, n_next = counted(lambda: client.get(f"/api/study/sessions/{sid}/next?ahead={ahead}"))
    uid = nxt["uid"]
    question, n_question = counted(lambda: client.get(f"/api/questions/{uid}"))
    letter = question["alternatives"][0]["letter"]
    attempt, n_answer = counted(lambda: post(client, f"/api/questions/{uid}/attempts",
                                             {"response": letter, "session_id": sid}))
    n_rating = 0
    if attempt["rating_options"]:
        _, n_rating = counted(lambda: post(client, f"/api/attempts/{attempt['id']}/rating", {"rating": 3}))
    return {"next": 0 if ahead else n_next, "next_ahead": n_next if ahead else 0, "question": n_question,
            "answer": n_answer, "rating": n_rating}


def test_study_loop_stays_within_its_query_budget(student):
    sid = post(student, "/api/study/sessions", {"filters": {"exam": "poscomp", "edition": "2026"}}).json()["id"]
    # past NEW_EVERY, so due reviews are mixed in; items ahead asked for every third card
    cards = [study_one_card(student, sid, ahead=3 if i % 3 == 0 else 0) for i in range(12)]
    worst = {step: max(card[step] for card in cards) for step in BUDGET}
    over = {step: (worst[step], BUDGET[step]) for step in BUDGET if worst[step] > BUDGET[step]}
    assert not over, f"queries over budget (used, budget): {over}"
    # and they don't grow as the session goes on (an N+1 over the session's attempts would)
    assert cards[-2]["next"] <= cards[1]["next"] + 1 and cards[-3]["next_ahead"] <= cards[0]["next_ahead"] + 1
