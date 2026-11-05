"""The user's own account (/api/me): profile, education, target exams, time zone, e-mail and password. Every
endpoint acts on the logged-in user only (no ids: nothing else to reach); see docs/security.md."""
import json

import pytest
from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.test import Client

from accounts.models import Profile
from content.models import AccessGrant, Exam, ExamEdition, License, Question

pytestmark = pytest.mark.django_db
User = get_user_model()


@pytest.fixture
def ana():
    return User.objects.create_user("ana", password="old-Pass-123", email="ana@example.com")


def client_for(user) -> Client:
    c = Client()
    c.force_login(user)
    return c


def put(client, path, body):
    return client.put(path, json.dumps(body), content_type="application/json")


def post(client, path, body):
    return client.post(path, json.dumps(body), content_type="application/json")


def test_needs_login():
    assert Client().get("/api/me/profile").status_code == 401
    assert Client().put("/api/me/profile", "{}", content_type="application/json").status_code == 401


def test_profile_round_trip_and_normalization(ana):
    c = client_for(ana)
    got = c.get("/api/me/profile").json()
    assert (got["username"], got["email"], got["display_name"], got["full_name"]) == ("ana", "ana@example.com", "ana", "")
    body = {"full_name": "  Ana Maria Souza ", "phone": "(85) 99999-0000", "postal_code": "60020-181",
            "street": "Rua X", "number": "10", "city": "Fortaleza", "state": "ce", "goals": "Mestrado",
            "daily_goal": 30, "birth_date": "1995-03-01"}
    out = put(c, "/api/me/profile", body).json()
    assert (out["full_name"], out["phone"], out["postal_code"], out["state"]) == (
        "Ana Maria Souza", "85999990000", "60020181", "CE")
    assert out["display_name"] == "Ana"  # first word of the full name
    assert c.get("/api/auth/me").json()["display_name"] == "Ana"
    out = put(c, "/api/me/profile", {**body, "preferred_name": "Aninha"}).json()
    assert out["display_name"] == "Aninha"
    # a PUT is the whole form: fields left out are cleared
    assert put(c, "/api/me/profile", {"full_name": "Ana"}).json()["city"] == ""


@pytest.mark.parametrize("bad", [{"postal_code": "1234"}, {"phone": "123"}, {"state": "XX"},
                                 {"birth_date": "2999-01-01"}, {"daily_goal": 0}, {"full_name": "x" * 151}])
def test_profile_validation(ana, bad):
    assert put(client_for(ana), "/api/me/profile", bad).status_code == 422


def test_education_and_target_exams_replace_the_list(ana):
    c = client_for(ana)
    education = [{"level": "bachelor", "course": "Computação", "institution": "UFC", "start_year": 2014,
                  "end_year": 2019, "status": "completed"},
                 {"level": "master", "course": "Computação", "institution": "UFC", "status": "in_progress"}]
    assert put(c, "/api/me/education", education).json()["education"][1]["level"] == "master"
    assert put(c, "/api/me/education", education[:1]).json()["education"] == [education[0]]
    assert put(c, "/api/me/education", [{**education[0], "end_year": 2010}]).status_code == 422  # ends before start
    assert put(c, "/api/me/education", [{"level": "wizard"}]).status_code == 422
    assert put(c, "/api/me/education", [education[0]] * 21).status_code == 422

    # target exams link to an exam of the app only when the user can see it
    poscomp = Exam.objects.create(slug="poscomp", title="POSCOMP", language="pt")
    Exam.objects.create(slug="gre_math", title="GRE Mathematics", language="en")
    edition = ExamEdition.objects.create(exam=poscomp, edition="2026", license=License.PUBLIC_DOMAIN)
    Question.objects.create(uid="poscomp-2026-01", edition=edition, number=1, stem="?", answer="A")
    AccessGrant.objects.create(user=ana, edition=edition)
    out = put(c, "/api/me/target-exams", [{"name": "poscomp", "date": "2027-09-20"},
                                          {"name": "GRE Mathematics"}, {"name": "Concurso PF"}]).json()
    assert [(t["name"], t["exam"], t["date"]) for t in out["target_exams"]] == [
        ("poscomp", "poscomp", "2027-09-20"), ("GRE Mathematics", None, None), ("Concurso PF", None, None)]
    assert put(c, "/api/me/target-exams", [{"name": "  "}]).status_code == 422


def test_time_zone(ana):
    c = client_for(ana)
    assert put(c, "/api/me/time-zone", {"time_zone": "America/Fortaleza"}).status_code == 204
    assert Profile.objects.get(user=ana).time_zone == "America/Fortaleza"
    assert put(c, "/api/me/time-zone", {"time_zone": "Mars/Base"}).status_code == 422


def test_change_email_needs_the_password_and_a_free_address(ana):
    User.objects.create_user("bia", email="Bia@Example.com")
    c = client_for(ana)
    assert post(c, "/api/me/email", {"email": "new@example.com", "password": "wrong"}).status_code == 400
    assert post(c, "/api/me/email", {"email": "not-an-email", "password": "old-Pass-123"}).status_code == 422
    assert post(c, "/api/me/email", {"email": "bia@example.com", "password": "old-Pass-123"}).status_code == 422
    assert post(c, "/api/me/email", {"email": "new@example.com", "password": "old-Pass-123"}).json()["email"] == \
        "new@example.com"
    with pytest.raises(IntegrityError):  # the database enforces it too (ignoring case)
        User.objects.create_user("cid", email="NEW@example.com")


def test_users_without_email_dont_clash():
    User.objects.create_user("a")
    User.objects.create_user("b")  # two empty e-mails are fine


def test_change_password(ana):
    c = client_for(ana)
    assert post(c, "/api/me/password", {"current_password": "wrong", "new_password": "x"}).status_code == 400
    weak = post(c, "/api/me/password", {"current_password": "old-Pass-123", "new_password": "123"})
    assert weak.status_code == 422 and "too short" in weak.json()["detail"]
    assert post(c, "/api/me/password", {"current_password": "old-Pass-123",
                                        "new_password": "a-New-pass-456"}).status_code == 204
    assert c.get("/api/me/profile").status_code == 200  # still logged in here
    ana.refresh_from_db()
    assert ana.check_password("a-New-pass-456")


def test_password_checks_are_throttled(ana):
    c = client_for(ana)
    statuses = [post(c, "/api/me/password", {"current_password": "wrong", "new_password": "x"}).status_code
                for _ in range(12)]
    assert statuses[:10] == [400] * 10 and statuses[10:] == [429, 429]


def test_each_user_sees_only_their_own(ana):
    bia = User.objects.create_user("bia")
    put(client_for(ana), "/api/me/profile", {"full_name": "Ana Souza", "city": "Fortaleza"})
    assert client_for(bia).get("/api/me/profile").json()["full_name"] == ""
