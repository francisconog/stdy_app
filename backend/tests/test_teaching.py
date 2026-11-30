"""The teacher's area: owners manage only their own decks (anything else is a 404, an IDOR check), give students
access, upload decks, and see statistics that are aggregate only and hidden below the minimum number of students."""
import json
from datetime import date, timedelta

import pytest
from django.utils import timezone

from content.models import AccessGrant, DeckStatus, ExamEdition, License, Question
from study.models import Attempt
from tests.test_access import User, apkg, client_for, visible, world  # noqa: F401 (world is a fixture)
from tests.test_anki_cards import NOTES

pytestmark = pytest.mark.django_db


def patch(client, url, body):
    return client.patch(url, json.dumps(body), content_type="application/json")


def post(client, url, body):
    return client.post(url, json.dumps(body), content_type="application/json")


def test_decks_are_the_owners_own(world):
    users, decks, _ = world
    ana, bia, stu = (client_for(users[u]) for u in ("ana", "bia", "stu"))
    listed = ana.get("/api/teaching/decks").json()
    assert [d["edition"] for d in listed] == ["penal"]  # not bia's deck, not exam editions
    assert listed[0] | {"imported_at": None} == {
        "id": decks["ana"].pk, "exam": "anki_cards", "edition": "penal", "title": "Penal", "status": "published",
        "in_revision": False, "license": "sellable", "students_can_see": True, "cards": 2, "students": 0, "owner": "ana",
        "imported_at": None}
    assert {d["edition"] for d in client_for(users["admin"]).get("/api/teaching/decks").json()} == {"penal", "civil"}
    assert stu.get("/api/teaching/decks").status_code == 403

    other = decks["bia"].pk
    for url in (f"/api/teaching/decks/{other}/students", f"/api/teaching/decks/{other}/stats"):
        assert ana.get(url).status_code == 404
    assert patch(ana, f"/api/teaching/decks/{other}", {"title": "Mine now"}).status_code == 404
    assert post(ana, f"/api/teaching/decks/{other}/students", {"student": "stu"}).status_code == 404
    assert ExamEdition.objects.get(pk=other).title == "Civil"

    r = patch(ana, f"/api/teaching/decks/{decks['ana'].pk}", {"title": " Direito Penal ", "status": "draft"}).json()
    assert (r["title"], r["status"]) == ("Direito Penal", "draft")
    assert patch(ana, f"/api/teaching/decks/{decks['ana'].pk}", {"status": "deleted"}).status_code == 422
    assert patch(bia, f"/api/teaching/decks/{decks['ana'].pk}", {"status": "archived"}).status_code == 404


def test_giving_access(world):
    users, decks, _ = world
    ana = client_for(users["ana"])
    url = f"/api/teaching/decks/{decks['ana'].pk}/students"
    assert post(ana, url, {"student": "nobody"}).json() == {"detail": "No active account with that username or e-mail."}
    assert post(ana, url, {"student": "ana"}).status_code == 422  # herself
    past = (date.today() - timedelta(days=2)).isoformat()
    assert post(ana, url, {"student": "stu", "expires_at": past}).json() == {
        "detail": "The end date must be in the future."}

    r = post(ana, url, {"student": "STU@example.com", "expires_at": (date.today() + timedelta(days=30)).isoformat()})
    assert r.status_code == 201 and r.json()["username"] == "stu" and r.json()["expires_at"]
    grant = AccessGrant.objects.get(user=users["stu"], edition=decks["ana"])
    assert grant.granted_by == users["ana"] and grant.source == AccessGrant.Source.MANUAL
    assert post(ana, url, {"student": "stu"}).json() == {"detail": "stu already has access to this deck."}
    assert [s["username"] for s in ana.get(url).json()] == ["stu"]
    assert ana.get("/api/teaching/decks").json()[0]["students"] == 1

    ExamEdition.objects.filter(pk=decks["ana"].pk).update(status=DeckStatus.ARCHIVED)
    User.objects.create_user("new", password="pw")
    assert post(ana, url, {"student": "new"}).json() == {"detail": "An archived deck takes no new students."}


def test_uploading_through_the_api(world, tmp_path):
    users, decks, _ = world
    ana = client_for(users["ana"])
    assert ana.post("/api/teaching/decks", {"file": apkg(tmp_path)}).json() == {
        "detail": "Confirm that you hold the rights to publish this deck."}
    r = ana.post("/api/teaching/decks", {"file": apkg(tmp_path), "title": "Criminologia", "rights": "true"})
    assert r.status_code == 201, r.content
    body = r.json()
    assert body["created"] and body["cards"] == 3 and body["deck"]["status"] == "draft"
    new = ExamEdition.objects.get(pk=body["deck"]["id"])
    assert (new.owner, new.license) == (users["ana"], License.SELLABLE)

    r = ana.post(f"/api/teaching/decks/{new.pk}/upload", {"file": apkg(tmp_path), "rights": "true"})
    assert r.status_code == 200 and r.json()["created"] is False
    assert ana.post(f"/api/teaching/decks/{decks['bia'].pk}/upload",
                    {"file": apkg(tmp_path), "rights": "true"}).status_code == 404
    bad = ana.post("/api/teaching/decks", {"file": _not_a_zip(), "rights": "true"},
                   HTTP_ACCEPT_LANGUAGE="pt-BR")
    assert bad.json() == {"detail": "Este não é um pacote do Anki (.apkg): exporte o baralho pelo Anki."}
    assert client_for(users["stu"]).post("/api/teaching/decks", {"file": apkg(tmp_path),
                                                                 "rights": "true"}).status_code == 403


def _not_a_zip():
    from django.core.files.uploadedfile import SimpleUploadedFile
    return SimpleUploadedFile("deck.apkg", b"not a zip")


def answer(user, question, correct: bool, days_ago: int = 0):
    a = Attempt.objects.create(user=user, question=question, response="A" if correct else "B", is_correct=correct)
    Attempt.objects.filter(pk=a.pk).update(created_at=timezone.now() - timedelta(days=days_ago))


def test_statistics_are_aggregate_and_need_enough_students(world, settings):
    users, decks, _ = world
    settings.TEACHING_MIN_STUDENTS = 2
    ana = client_for(users["ana"])
    url = f"/api/teaching/decks/{decks['ana'].pk}/stats"
    one, two = decks["ana"].questions.order_by("number")
    AccessGrant.objects.create(user=users["stu"], edition=decks["ana"])
    answer(users["stu"], one, False)
    hidden = ana.get(url).json()
    assert (hidden["students"], hidden["min_students"], hidden["available"]) == (1, 2, False)
    assert hidden["active_7d"] is None and hidden["hardest"] == [] and hidden["per_day"] == []

    other = User.objects.create_user("other", password="pw")
    AccessGrant.objects.create(user=other, edition=decks["ana"])
    answer(other, one, False, days_ago=1)
    answer(other, one, True, days_ago=10)
    answer(other, two, True, days_ago=40)
    answer(users["ana"], two, False)  # the owner's own answers don't count
    s = ana.get(url).json()
    assert s["available"] and (s["students"], s["active_7d"], s["active_30d"]) == (2, 2, 2)
    assert (s["answers_30d"], s["correct_rate_30d"]) == (3, 0.333)
    assert len(s["per_day"]) == 30 and sum(d["answers"] for d in s["per_day"]) == 3
    assert [(h["number"], h["answers"], h["wrong_rate"]) for h in s["hardest"]] == [(1, 3, 0.667)]
    flat = json.dumps(s)
    assert not any(f'"{name}"' in flat for name in ("stu", "other", "username"))  # nobody's own data


# --- students are never cut off ----------------------------------------------------------------------------
def test_a_deck_with_students_goes_back_to_draft_and_they_keep_it(world):
    """Back to draft after being published, a deck is being revised: its students keep it, marked as such."""
    users, decks, _ = world
    ana, stu = client_for(users["ana"]), client_for(users["stu"])
    AccessGrant.objects.create(user=users["stu"], edition=decks["ana"])
    r = patch(ana, f"/api/teaching/decks/{decks['ana'].pk}", {"status": "draft"})
    assert r.status_code == 200 and r.json()["status"] == "draft" and r.json()["in_revision"] is True
    [listed] = stu.get("/api/study/decks").json()
    assert (listed["edition"], listed["in_revision"], listed["cards"]) == ("penal", True, 2)
    assert stu.get("/api/questions/anki_cards-penal-001").json()["deck_in_revision"] is True
    patch(ana, f"/api/teaching/decks/{decks['ana'].pk}", {"status": "published"})
    assert stu.get("/api/study/decks").json()[0]["in_revision"] is False

    # a deck never published is still its owner's alone, even for students already given access
    fresh = ExamEdition.objects.create(exam_id="anki_cards", edition="novo", owner=users["ana"],
                                       license=License.SELLABLE, status=DeckStatus.DRAFT)
    Question.objects.create(uid="anki_cards-novo-001", edition=fresh, number=1, stem="x", answer="A")
    AccessGrant.objects.create(user=users["stu"], edition=fresh)
    assert fresh.published_at is None and not fresh.in_revision
    assert [d["edition"] for d in stu.get("/api/study/decks").json()] == ["penal"]


def test_students_keep_a_deck_whatever_happens_to_its_teacher(world):
    users, decks, _ = world
    stu = users["stu"]
    AccessGrant.objects.create(user=stu, edition=decks["ana"])
    ExamEdition.objects.filter(pk=decks["ana"].pk).update(status=DeckStatus.ARCHIVED)  # stopped selling it
    assert visible(stu) == {"penal"}
    users["ana"].role = "student"  # no longer a teacher
    users["ana"].save()
    assert visible(stu) == {"penal"}
    users["ana"].is_active = False  # account closed
    users["ana"].save()
    assert visible(stu) == {"penal"}
    # and the deck can't be deleted while it has students (the grants protect it)
    admin = client_for(users["admin"])
    r = admin.post(f"/admin/content/examedition/{decks['ana'].pk}/delete/", {"post": "yes"})
    assert r.status_code == 200 and ExamEdition.objects.filter(pk=decks["ana"].pk).exists()
    assert visible(stu) == {"penal"}


NOTE_2 = NOTES[2]  # note id 200: card 2


def test_a_new_version_replaces_the_deck(world, tmp_path):
    """Like a catalog: the new version wins (content, edits made in the app), cards it dropped are hidden with
    their history kept, and every card keeps its number, so progress stays on the right card."""
    users, _, _ = world
    ana, stu = client_for(users["ana"]), client_for(users["stu"])
    r = ana.post("/api/teaching/decks", {"file": apkg(tmp_path), "title": "Criminologia", "rights": "true"})
    deck = ExamEdition.objects.get(pk=r.json()["deck"]["id"])
    patch(ana, f"/api/teaching/decks/{deck.pk}", {"status": "published"})
    AccessGrant.objects.create(user=users["stu"], edition=deck)
    card = {n: deck.questions.get(number=n) for n in (1, 2, 3)}
    answer(users["stu"], card[2], True)
    # the teacher edits card 1 in the app (statement and default explanation)
    Question.objects.filter(pk=card[1].pk).update(stem="Edited in the app", locked=True)
    Question.objects.filter(pk=card[1].pk).update(explanation="Mine", explanation_updated_by=users["ana"])

    # version 2: note 200 (card 2) deleted in Anki, note 300 (card 3) changed, a new note added
    changed = [(300, NOTES[0][1], [NOTES[0][2][0], "Terceira, reescrita. CERTO ou ERRADO.", "ERRADO. Agora não."]),
               NOTES[1], (400, "Teorias Criminológicas", ["CRIMINOLOGIA", "Nova assertiva. CERTO ou ERRADO.",
                                                          "CERTO. Nova."])]
    r = ana.post(f"/api/teaching/decks/{deck.pk}/upload", {"file": apkg(tmp_path, changed), "rights": "true"})
    assert r.status_code == 200, r.content
    by_number = {q.number: q for q in deck.questions.all()}
    assert set(by_number) == {1, 2, 3, 4}  # the new card is 4: number 2 isn't reused
    assert by_number[2].removed and by_number[2].uid == card[2].uid
    assert "Terceira, reescrita" in by_number[3].stem and by_number[3].answer == "B"
    assert "labelling approach" in by_number[1].stem and not by_number[1].locked  # the new version won
    assert by_number[1].explanation_updated_by is None and "Seletivo" in by_number[1].explanation
    listed = {q["number"] for q in stu.get(f"/api/questions?exam=anki_cards&edition={deck.edition}").json()["items"]}
    assert listed == {1, 3, 4}
    assert stu.get(f"/api/questions/{card[2].uid}").status_code == 404
    assert ana.get("/api/teaching/decks").json()[0]["cards"] == 3
    assert Attempt.objects.filter(user=users["stu"], question=card[2]).exists()  # history kept

    # version 3 brings card 2 back, with its history
    r = ana.post(f"/api/teaching/decks/{deck.pk}/upload", {"file": apkg(tmp_path, [*changed, NOTE_2]),
                                                           "rights": "true"})
    assert r.status_code == 200
    assert not deck.questions.get(number=2).removed
    assert stu.get(f"/api/questions/{card[2].uid}").status_code == 200
    assert Attempt.objects.filter(user=users["stu"], question=card[2]).count() == 1
