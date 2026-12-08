"""API: session login with CSRF, browsing with licensing, question details, answering."""
import json
import re
import uuid

from io import StringIO

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client
from django.utils import timezone

from content.models import AccessGrant, ExamEdition, License, Question
from study.models import Attempt
from tests.local_data import POSCOMP_2026, needs_data, require_data

pytestmark = pytest.mark.django_db
PASSWORD = "pw-test-123456"


@pytest.fixture
def content(settings, tmp_path):
    require_data(POSCOMP_2026)
    settings.MEDIA_ROOT = tmp_path / "media"
    call_command("import_ingest", "--exam", "poscomp", "--edition", "2026", stdout=StringIO())


def logged_in(username: str, staff: bool) -> Client:
    get_user_model().objects.create_user(username, password=PASSWORD, role="admin" if staff else "student")
    client = Client(enforce_csrf_checks=True)
    client.get("/api/auth/csrf")
    r = client.post("/api/auth/login", json.dumps({"username": username, "password": PASSWORD}),
                    content_type="application/json", HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
    assert r.status_code == 200, r.content
    return client


def grant(username: str, exam: str, edition: str) -> AccessGrant:
    return AccessGrant.objects.create(user=get_user_model().objects.get(username=username),
                                      edition=ExamEdition.objects.get(exam_id=exam, edition=edition))


def post(client: Client, url: str, data: dict | None = None):
    return client.post(url, json.dumps(data or {}), content_type="application/json",
                       HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)


@pytest.fixture
def owner(content):
    return logged_in("owner", staff=True)


@pytest.fixture
def friend(content):
    return logged_in("friend", staff=False)


def test_login_requires_csrf_and_valid_credentials():
    get_user_model().objects.create_user("u", password=PASSWORD)
    c = Client(enforce_csrf_checks=True)
    body = json.dumps({"username": "u", "password": PASSWORD})
    assert c.post("/api/auth/login", body, content_type="application/json").status_code == 403  # no CSRF token
    c.get("/api/auth/csrf")
    token = c.cookies["csrftoken"].value
    bad = json.dumps({"username": "u", "password": "wrong"})
    assert c.post("/api/auth/login", bad, content_type="application/json", HTTP_X_CSRFTOKEN=token).status_code == 400
    r = c.post("/api/auth/login", body, content_type="application/json", HTTP_X_CSRFTOKEN=token)
    assert r.status_code == 200 and r.json()["username"] == "u"
    assert c.get("/api/auth/me").status_code == 200
    assert post(c, "/api/auth/logout").status_code == 204
    assert c.get("/api/auth/me").status_code == 401


def test_endpoints_need_a_session(content):
    c = Client()
    for url in ("/api/taxonomy", "/api/exams", "/api/questions", "/api/questions/poscomp-2026-01"):
        assert c.get(url).status_code == 401, url


def test_lists_respect_licensing(owner, friend):
    assert owner.get("/api/questions").json()["count"] == 70
    assert friend.get("/api/questions").json()["count"] == 0  # everything is private
    assert friend.get("/api/exams").json() == []
    assert friend.get("/api/questions/poscomp-2026-01").status_code == 404
    Question.objects.filter(uid="poscomp-2026-01").update(license=License.OWNED)
    assert friend.get("/api/questions").json()["count"] == 0  # shareable, but no access to the deck
    grant("friend", "poscomp", "2026")
    assert [q["uid"] for q in friend.get("/api/questions").json()["items"]] == ["poscomp-2026-01"]


def test_list_filters_and_pagination(owner):
    page = owner.get("/api/questions?exam=poscomp&edition=2026&page=2").json()
    assert page["count"] == 70 and len(page["items"]) == 20 and page["items"][0]["number"] == 21
    subject = Question.objects.get(uid="poscomp-2026-13").label.subject_id
    items = owner.get(f"/api/questions?subject={subject}").json()["items"]
    assert items and all(i["subject_id"] == subject for i in items)
    assert owner.get("/api/questions?q=Jacobiana").json()["count"] >= 1
    def counted(query: str = "") -> int:
        taxonomy = owner.get(f"/api/taxonomy{query}").json()
        return sum(s["question_count"] for f in taxonomy for c in f["courses"] for s in c["subjects"])

    assert counted() == Question.objects.filter(label__subject__isnull=False).count()
    assert counted("?exam=poscomp&edition=2026") == counted()  # counts of one deck / edition
    assert counted("?exam=poscomp&edition=1999") == counted("?exam=gre") == counted("?type=flashcard") == 0
    sbc = {"slug": "sbc", "name": "SBC", "full_name": "Sociedade Brasileira de Computação"}
    assert owner.get("/api/exams").json()[0]["board"] == sbc
    fundatec = {"slug": "fundatec", "name": "Fundatec",
                "full_name": "Fundação Universidade-Empresa de Tecnologia e Ciências"}
    assert owner.get("/api/exams").json()[0]["editions"][0] == {"edition": "2026", "title": "", "year": 2026,
                                                                "board": fundatec, "question_count": 70}


def test_detail_hides_answer_and_links_figures(owner):
    d = owner.get("/api/questions/poscomp-2026-31").json()
    assert "answer" not in d and "correct_answer" not in d
    assert re.search(r"\]\(/media/questions/poscomp/2026/page_08_fig_001\.png\?v=[0-9a-f]{16}\)", d["stem"])
    assert [a["letter"] for a in d["alternatives"]] == list("ABCD")
    assert (d["previous_uid"], d["next_uid"]) == ("poscomp-2026-30", "poscomp-2026-32")
    assert d["subject"]["id"] and d["record"] is None


def test_answering(owner):
    q = Question.objects.get(uid="poscomp-2026-13")
    wrong = next(a["letter"] for a in q.alternatives if a["letter"] != q.answer)

    assert post(owner, "/api/questions/poscomp-2026-13/attempts", {"response": "Z"}).status_code == 422
    r = post(owner, "/api/questions/poscomp-2026-13/attempts", {"response": q.answer, "time_spent_ms": 30000})
    assert r.status_code == 201
    body = r.json()
    assert body["is_correct"] is True and body["correct_answer"] == q.answer and body["times_seen"] == 1
    assert body["card"] is None and body["counts_for_schedule"] is True  # waits for the user's rating
    assert [o["name"] for o in body["rating_options"]] == ["again", "hard", "good", "easy"]

    assert post(owner, f"/api/attempts/{body['id']}/rating", {"rating": 5}).status_code == 422
    card = post(owner, f"/api/attempts/{body['id']}/rating", {"rating": 3}).json()
    assert card["subject_id"] == q.label.subject_id and card["reps"] == 1
    assert post(owner, f"/api/attempts/{body['id']}/rating", {"rating": 3}).status_code == 422  # rated once

    body = post(owner, "/api/questions/poscomp-2026-13/attempts", {"response": wrong}).json()
    assert body["is_correct"] is False and body["times_seen"] == 2
    assert body["counts_for_schedule"] is False and body["card"] is None  # same question within 24 h
    assert [i["uid"] for i in owner.get("/api/questions?status=wrong").json()["items"]] == ["poscomp-2026-13"]
    assert owner.get("/api/questions/poscomp-2026-13").json()["record"]["times_seen"] == 2

    annulled = post(owner, "/api/questions/poscomp-2026-09/attempts", {"response": "A"}).json()
    assert annulled["is_correct"] is None and annulled["card"] is None and annulled["annulled"]


def test_answering_needs_csrf_and_visibility(owner, friend):
    c = owner
    no_csrf = c.post("/api/questions/poscomp-2026-13/attempts", json.dumps({"response": "A"}),
                     content_type="application/json")
    assert no_csrf.status_code == 403
    assert post(friend, "/api/questions/poscomp-2026-13/attempts", {"response": "A"}).status_code == 404


def test_frontend_schema_is_up_to_date():
    """frontend/openapi.json (source of the TypeScript types) must match the API. If this fails, run
    `npm run gen:api` in frontend/ and commit the result."""
    from pathlib import Path

    from config.api import api

    committed = json.loads((Path(__file__).resolve().parents[2] / "frontend" / "openapi.json").read_text())
    assert committed == json.loads(json.dumps(api.get_openapi_schema())), "run `npm run gen:api` in frontend/"


def test_repeat_and_study_session_api(owner, friend):
    q = Question.objects.get(uid="poscomp-2026-13")
    assert owner.put("/api/questions/poscomp-2026-13/repeat", json.dumps({"repeat": True}), content_type="application/json",
                     HTTP_X_CSRFTOKEN=owner.cookies["csrftoken"].value).json() == {"repeat": True}
    assert owner.get("/api/questions/poscomp-2026-13").json()["record"]["repeat"] is True
    assert [i["uid"] for i in owner.get("/api/questions?status=repeat").json()["items"]] == ["poscomp-2026-13"]

    ov = owner.get("/api/study/overview?exam=poscomp&edition=2026").json()
    assert ov == {"questions": 68, "new": 68, "due_subjects": 0, "due_flashcards": 0, "repeat": 1}  # 70 minus 2 annulled

    s = post(owner, "/api/study/sessions", {"filters": {"exam": "poscomp", "edition": "2026"}})
    assert s.status_code == 201
    sid = s.json()["id"]
    nxt = owner.get(f"/api/study/sessions/{sid}/next").json()
    assert (nxt["uid"], nxt["reason"]) == ("poscomp-2026-13", "repeat")
    body = post(owner, "/api/questions/poscomp-2026-13/attempts", {"response": q.answer, "session_id": sid}).json()
    assert body["repeat"] is False  # answered right: out of the repeat queue
    assert post(owner, f"/api/study/sessions/{sid}/skip", {"uid": "poscomp-2026-01"}).status_code == 204
    assert owner.get(f"/api/study/sessions/{sid}").json()["answered"] == 1
    summary = post(owner, f"/api/study/sessions/{sid}/end").json()
    assert (summary["answered"], summary["correct"]) == (1, 1) and summary["ended_at"]
    assert owner.get(f"/api/study/sessions/{sid}/next").json()["uid"] is None

    assert friend.get(f"/api/study/sessions/{sid}").status_code == 404  # not their session


def test_studying_through_a_lost_connection(owner, friend):
    """The session serves items ahead with their answer keys; answers come back late, each once."""
    sid = post(owner, "/api/study/sessions", {"filters": {"exam": "poscomp", "edition": "2026"}}).json()["id"]
    nxt = owner.get(f"/api/study/sessions/{sid}/next").json()
    assert nxt["ahead"] == [] and nxt["answer"] == Question.objects.get(uid=nxt["uid"]).answer
    nxt = owner.get(f"/api/study/sessions/{sid}/next?ahead=3").json()
    uids = [nxt["uid"]] + [a["uid"] for a in nxt["ahead"]]
    assert len(set(uids)) == 4
    assert all(a["answer"] == Question.objects.get(uid=a["uid"]).answer for a in nxt["ahead"])
    assert owner.get(f"/api/study/sessions/{sid}/next?ahead=6").status_code == 422
    assert friend.get(f"/api/study/sessions/{sid}/next?ahead=3").status_code == 404

    q = Question.objects.get(uid="poscomp-2026-13")
    answer = {"response": q.answer, "session_id": sid, "client_id": str(uuid.uuid4()), "answered_ms_ago": 90_000,
              "rating": 3}
    first = post(owner, "/api/questions/poscomp-2026-13/attempts", answer)
    retry = post(owner, "/api/questions/poscomp-2026-13/attempts", answer)
    assert first.status_code == retry.status_code == 201 and first.json()["id"] == retry.json()["id"]
    assert retry.json()["card"]["reps"] == 1 and retry.json()["rating_options"] == []  # rated with the answer
    attempt = Attempt.objects.get(pk=first.json()["id"])
    assert 89 <= (timezone.now() - attempt.created_at).total_seconds() <= 120
    assert owner.get(f"/api/study/sessions/{sid}").json()["answered"] == 1
    reused = post(owner, "/api/questions/poscomp-2026-15/attempts", {**answer, "response": "A"})
    assert reused.status_code == 422  # one id, one answer
    too_old = {**answer, "client_id": str(uuid.uuid4()), "answered_ms_ago": 8 * 24 * 3600 * 1000}
    assert post(owner, "/api/questions/poscomp-2026-13/attempts", too_old).status_code == 422


@needs_data(POSCOMP_2026)
@pytest.mark.django_db(transaction=True)
def test_rating_outside_a_test_transaction(settings, tmp_path):
    """pytest-django wraps tests in a transaction, which hides missing @transaction.atomic around
    select_for_update. This test runs with real autocommit, like the server."""
    settings.MEDIA_ROOT = tmp_path / "media"
    call_command("import_ingest", "--exam", "poscomp", "--edition", "2026", stdout=StringIO())
    client = logged_in("u", staff=True)
    q = Question.objects.get(uid="poscomp-2026-13")
    body = post(client, "/api/questions/poscomp-2026-13/attempts", {"response": q.answer}).json()
    r = post(client, f"/api/attempts/{body['id']}/rating", {"rating": 4})
    assert r.status_code == 200 and r.json()["reps"] == 1


def put(client: Client, url: str, data: dict):
    return client.put(url, json.dumps(data), content_type="application/json",
                      HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)


def test_explanations(owner, friend):
    url = "/api/questions/poscomp-2026-01/explanation"
    assert owner.get("/api/questions/poscomp-2026-01").json()["has_explanation"] is False
    assert owner.get(url).json() == {"default": "", "default_updated_at": None, "mine": None,
                                     "mine_updated_at": None, "can_edit_default": True}
    assert friend.get(url).status_code == 404  # private content stays invisible
    assert put(friend, url + "/mine", {"text": "x"}).status_code == 404

    body = put(owner, url, {"text": " By $x^2$. "}).json()
    assert body["default"] == "By $x^2$." and body["default_updated_at"]
    q = Question.objects.get(uid="poscomp-2026-01")
    assert q.explanation_updated_by.username == "owner"
    call_command("import_ingest", "--exam", "poscomp", "--edition", "2026", stdout=StringIO())
    assert Question.objects.get(uid="poscomp-2026-01").explanation == "By $x^2$."  # re-import keeps it

    Question.objects.filter(uid="poscomp-2026-01").update(license=License.OWNED)
    grant("friend", "poscomp", "2026")
    assert friend.get(url).json()["default"] == "By $x^2$."
    assert friend.get(url).json()["can_edit_default"] is False
    assert put(friend, url, {"text": "mine now"}).status_code == 403
    mine = put(friend, url + "/mine", {"text": "My way"}).json()
    assert (mine["mine"], mine["default"]) == ("My way", "By $x^2$.")
    detail = friend.get("/api/questions/poscomp-2026-01").json()
    assert detail["has_my_explanation"] is True and detail["record"]["times_seen"] == 0
    assert owner.get(url).json()["mine"] is None  # only the author sees their own
    # writing an explanation is not answering: the question is still unseen
    assert "poscomp-2026-01" in [i["uid"] for i in friend.get("/api/questions?status=unseen").json()["items"]]
    assert friend.get("/api/questions?status=seen").json()["count"] == 0
    cleared = put(friend, url + "/mine", {"text": "  "}).json()
    assert (cleared["mine"], cleared["mine_updated_at"]) == (None, None)


def test_only_the_decks_owner_and_admins_edit_questions(owner, friend):
    """`owner` here is an admin. A deck's owner edits its questions; a student with access may not."""
    url = "/api/questions/poscomp-2026-31/content"
    deck_owner = logged_in("deckowner", staff=False)
    get_user_model().objects.filter(username="deckowner").update(role="owner", is_staff=True)
    ExamEdition.objects.filter(exam_id="poscomp", edition="2026").update(owner=get_user_model().objects.get(username="deckowner"))
    Question.objects.filter(uid="poscomp-2026-31").update(license=License.OWNED)
    grant("friend", "poscomp", "2026")

    assert owner.get("/api/questions/poscomp-2026-31").json()["can_edit"] is True
    assert friend.get("/api/questions/poscomp-2026-31").json()["can_edit"] is False
    assert friend.get(url).status_code == 403
    assert put(friend, url, {"stem": "x", "alternatives": [], "items": [], "answer": None,
                             "annulled": True}).status_code == 403
    assert Question.objects.get(uid="poscomp-2026-31").locked is False

    assert deck_owner.get("/api/questions/poscomp-2026-31").json()["can_edit"] is True
    content = deck_owner.get(url).json()
    assert put(deck_owner, url, {**content, "stem": "Fixed by its owner."}).json()["locked"] is True
    ExamEdition.objects.filter(exam_id="poscomp", edition="2026").update(owner=None)  # not theirs any more
    assert deck_owner.get(url).status_code == 404


def test_editing_a_question(owner):
    url = "/api/questions/poscomp-2026-31/content"
    q = Question.objects.get(uid="poscomp-2026-31")
    content = owner.get(url).json()
    # raw text: figure links keep their ingest paths, mapped to URLs for the preview; the key is included
    assert content["stem"] == q.stem and content["answer"] == q.answer and content["locked"] is False
    assert content["figures"][0]["url"].startswith("/media/questions/poscomp/2026/")
    assert content["figures"][0]["ref"] in content["stem"]

    other = next(a["letter"] for a in q.alternatives if a["letter"] != q.answer)
    body = {**content, "stem": content["stem"] + "\n\nFixed typo.  ", "answer": other,
            "alternatives": [{**a, "text": a["text"] + " (edited)"} if a["letter"] == "A" else a
                             for a in content["alternatives"]]}
    saved = put(owner, url, body).json()
    assert saved["stem"].endswith("Fixed typo.") and saved["answer"] == other and saved["locked"] is True
    assert saved["alternatives"][0]["text"].endswith("(edited)")
    detail = owner.get("/api/questions/poscomp-2026-31").json()
    assert detail["stem"].endswith("Fixed typo.") and "/media/questions/" in detail["stem"]

    # grading follows the new key, and a re-import keeps the edit
    r = post(owner, "/api/questions/poscomp-2026-31/attempts", {"response": other}).json()
    assert r["is_correct"] is True
    call_command("import_ingest", "--exam", "poscomp", "--edition", "2026", stdout=StringIO())
    assert Question.objects.get(uid="poscomp-2026-31").answer == other

    # annulled: no key needed
    annulled = put(owner, url, {**saved, "answer": None, "annulled": True}).json()
    assert annulled["annulled"] is True and annulled["answer"] is None


@pytest.mark.parametrize("change, message", [
    ({"answer": "Z"}, "The answer must be one of A, B, C, D."),
    ({"answer": None}, "Choose the correct answer, or mark the question as annulled."),
    ({"answer": ["A"]}, "The answer must be one of A, B, C, D."),
    ({"stem": "  "}, "The statement can't be empty."),
    ({"alternatives": [{"letter": "A", "text": "only one"}]}, "The alternatives must stay A, B, C, D, in this order."),
    ({"items": [{"label": "1", "text": "x"}]}, "The items must stay –, in this order."),
])
def test_editing_rejects_what_doesnt_fit(owner, change, message):
    url = "/api/questions/poscomp-2026-31/content"
    content = owner.get(url).json()
    alternatives = [{**a, "text": ""} if a["letter"] == "B" else a for a in content["alternatives"]]
    assert put(owner, url, {**content, **change}).json() == {"detail": message}
    assert put(owner, url, {**content, "alternatives": alternatives}).json() == {
        "detail": "An alternative or item can't be empty."}
    assert Question.objects.get(uid="poscomp-2026-31").locked is False


def test_answer_shapes_per_kind():
    from content.api import answer_problem
    abcd = [{"letter": x, "text": x} for x in "ABCD"]
    multi = Question(kind="multiple_select", alternatives=abcd)
    assert answer_problem(multi, ["A", "C"], False) is None
    assert answer_problem(multi, ["A", "A"], False) and answer_problem(multi, [], False)
    tf = Question(kind="true_false_items", items=[{"label": "0", "text": "x"}, {"label": "1", "text": "y"}])
    assert answer_problem(tf, [True, False], False) is None
    assert answer_problem(tf, [True], False) and answer_problem(tf, ["V", "F"], False)
    numeric = Question(kind="numeric")
    assert answer_problem(numeric, 42, False) is None and answer_problem(numeric, "0.5", False) is None
    assert answer_problem(numeric, "abc", False) and answer_problem(numeric, True, False)
    assert answer_problem(Question(kind="open"), None, False) is None
