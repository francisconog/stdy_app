"""The teacher's area: owners manage only their own decks (anything else is a 404, an IDOR check), give students
access, upload decks, and see statistics that are aggregate only and hidden below the minimum number of students."""
import json
from datetime import date, timedelta

import pytest
from django.utils import timezone

from content.models import AccessGrant, DeckStatus, ExamEdition, License, Question
from study import services
from study.models import Attempt, Card
from tests.test_access import User, apkg, client_for, visible, world  # noqa: F401 (world is a fixture)
from tests.test_anki_cards import NOTES

pytestmark = pytest.mark.django_db


def patch(client, url, body):
    return client.patch(url, json.dumps(body), content_type="application/json")


def post(client, url, body):
    return client.post(url, json.dumps(body), content_type="application/json")


def new_version(client, deck, file):
    """Preview a new version of `deck`, then apply it, as the teacher's area does."""
    r = client.post(f"/api/teaching/decks/{deck.pk}/versions", {"file": file, "rights": "true"})
    assert r.status_code == 201, r.content
    return client.post(f"/api/teaching/decks/{deck.pk}/versions/{r.json()['id']}/apply")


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
    assert ana.get(f"/api/teaching/decks/{other}/stats").status_code == 404
    assert patch(ana, f"/api/teaching/decks/{other}", {"title": "Mine now"}).status_code == 404
    assert ExamEdition.objects.get(pk=other).title == "Civil"

    r = patch(ana, f"/api/teaching/decks/{decks['ana'].pk}", {"title": " Direito Penal ", "status": "draft"}).json()
    assert (r["title"], r["status"]) == ("Direito Penal", "draft")
    assert patch(ana, f"/api/teaching/decks/{decks['ana'].pk}", {"status": "deleted"}).status_code == 422
    assert patch(bia, f"/api/teaching/decks/{decks['ana'].pk}", {"status": "archived"}).status_code == 404


def test_giving_access_to_the_catalog(world):
    """The teacher gives her catalog (every deck she owns) at a level; a higher level is an upgrade, given as a new
    grant, and the list shows each student once, at their highest level."""
    users, decks, _ = world
    ana, bia = client_for(users["ana"]), client_for(users["bia"])
    url = "/api/teaching/students"
    assert post(ana, url, {"student": "nobody"}).json() == {"detail": "No active account with that username or e-mail."}
    assert post(ana, url, {"student": "ana"}).json() == {"detail": "That's your own account."}
    assert post(ana, url, {"student": "stu", "level": 4}).status_code == 422
    past = (date.today() - timedelta(days=2)).isoformat()
    assert post(ana, url, {"student": "stu", "expires_at": past}).json() == {
        "detail": "The end date must be in the future."}

    end = (date.today() + timedelta(days=30)).isoformat()
    r = post(ana, url, {"student": "STU@example.com", "expires_at": end})
    assert r.status_code == 201
    assert {k: r.json()[k] for k in ("username", "level", "teacher")} == {"username": "stu", "level": 1, "teacher": None}
    grant = AccessGrant.objects.get(user=users["stu"])
    assert (grant.teacher, grant.edition, grant.level, grant.granted_by, grant.source) == (
        users["ana"], None, 1, users["ana"], AccessGrant.Source.MANUAL)
    assert visible(users["stu"]) == {"penal"}  # her deck, not bia's
    assert post(ana, url, {"student": "stu"}).json() == {"detail": "stu already has your catalog at this level or above."}

    # an upgrade: a new grant at the higher level; the list shows the highest
    assert post(ana, url, {"student": "stu", "level": 3, "expires_at": end}).status_code == 201
    assert post(ana, url, {"student": "stu", "level": 2}).status_code == 422  # already above
    [listed] = ana.get(url).json()
    assert (listed["username"], listed["level"]) == ("stu", 3)
    assert AccessGrant.objects.filter(user=users["stu"]).count() == 2

    # another teacher's students are hers alone; admins see everyone's, with whose catalog, and give in the admin
    assert bia.get(url).json() == []
    admin = client_for(users["admin"])
    assert [(s["username"], s["teacher"]) for s in admin.get(url).json()] == [("stu", "ana")]
    assert post(admin, url, {"student": "stu"}).status_code == 403
    stu = client_for(users["stu"])
    assert stu.get(url).status_code == 403 and post(stu, url, {"student": "bia"}).status_code == 403

    # access alone doesn't make a deck's student: answering its cards does
    assert ana.get("/api/teaching/decks").json()[0]["students"] == 0
    answer(users["stu"], decks["ana"].questions.first(), True)
    assert ana.get("/api/teaching/decks").json()[0]["students"] == 1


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

    r = new_version(ana, new, apkg(tmp_path))
    assert r.status_code == 200 and r.json()["status"] == "applied"
    assert ana.post(f"/api/teaching/decks/{decks['bia'].pk}/versions",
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
    AccessGrant.objects.create(user=other, teacher=users["ana"])  # her catalog
    idle = User.objects.create_user("idle", password="pw")
    AccessGrant.objects.create(user=idle, teacher=users["ana"])  # has access, never studied it: not a student
    assert ana.get(url).json()["students"] == 1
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
    their history kept, and every card keeps its number, so progress stays on the right card; a card whose
    answer changed starts over."""
    users, _, _ = world
    ana, stu = client_for(users["ana"]), client_for(users["stu"])
    r = ana.post("/api/teaching/decks", {"file": apkg(tmp_path), "title": "Criminologia", "rights": "true"})
    deck = ExamEdition.objects.get(pk=r.json()["deck"]["id"])
    patch(ana, f"/api/teaching/decks/{deck.pk}", {"status": "published"})
    AccessGrant.objects.create(user=users["stu"], edition=deck)
    card = {n: deck.questions.get(number=n) for n in (1, 2, 3)}
    answer(users["stu"], card[2], True)
    for n in (1, 3):  # the student reviewed cards 1 and 3
        services.review(users["stu"], card[n], 3)
    # the teacher edits card 1 in the app (statement and default explanation)
    Question.objects.filter(pk=card[1].pk).update(stem="Edited in the app", locked=True)
    Question.objects.filter(pk=card[1].pk).update(explanation="Mine", explanation_updated_by=users["ana"])

    # version 2: note 200 (card 2) deleted in Anki, note 300 (card 3) changed, a new note added
    changed = [(300, NOTES[0][1], [NOTES[0][2][0], "Terceira, reescrita. CERTO ou ERRADO.", "ERRADO. Agora não."]),
               NOTES[1], (400, "Teorias Criminológicas", ["CRIMINOLOGIA", "Nova assertiva. CERTO ou ERRADO.",
                                                          "CERTO. Nova."])]
    r = new_version(ana, deck, apkg(tmp_path, changed))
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
    # card 3's answer flipped (CERTO -> ERRADO): the student starts it over, its review log kept; card 1's didn't
    restarted, kept = (Card.objects.get(user=users["stu"], question=card[n]) for n in (3, 1))
    assert (restarted.state, restarted.stability, restarted.reps) == (Card.State.LEARNING, None, 0)
    assert restarted.due <= timezone.now() and restarted.logs.count() == 1
    assert kept.reps == 1 and kept.stability is not None
    assert stu.get(f"/api/questions/{card[3].uid}").json()["answer_changed_at"]
    assert stu.get(f"/api/questions/{card[1].uid}").json()["answer_changed_at"] is None

    # version 3 brings card 2 back, with its history
    r = new_version(ana, deck, apkg(tmp_path, [*changed, NOTE_2]))
    assert r.status_code == 200
    assert not deck.questions.get(number=2).removed
    assert stu.get(f"/api/questions/{card[2].uid}").status_code == 200
    assert Attempt.objects.filter(user=users["stu"], question=card[2]).count() == 1


def test_a_new_version_is_previewed_then_applied_and_kept(world, tmp_path, settings):
    """The teacher sees what a new version would change, card by card, before anything changes; applied
    versions make the deck's history, with their packages; previews can be cancelled. Another owner's deck or
    version is a 404."""
    users, decks, _ = world
    ana, bia = client_for(users["ana"]), client_for(users["bia"])
    r = ana.post("/api/teaching/decks", {"file": apkg(tmp_path), "title": "Criminologia", "rights": "true"})
    deck = ExamEdition.objects.get(pk=r.json()["deck"]["id"])
    url = f"/api/teaching/decks/{deck.pk}/versions"
    [first] = ana.get(url).json()
    assert (first["number"], first["status"], first["counts"]["new"], first["uploaded_by"]) == (1, "applied", 3, "ana")
    Question.objects.filter(edition=deck, number=1).update(stem="Edited in the app", locked=True)

    # card 3 (note 300): answer flipped; card 1 (note 100): the app edit would be overwritten; card 2 (note 200)
    # dropped; note 400 new
    changed = [(300, NOTES[0][1], [NOTES[0][2][0], "Terceira, reescrita. CERTO ou ERRADO.", "ERRADO. Agora não."]),
               NOTES[1], (400, "Teorias Criminológicas", ["CRIMINOLOGIA", "Nova. CERTO ou ERRADO.", "CERTO. Nova."])]
    r = ana.post(url, {"file": apkg(tmp_path, changed), "rights": "true"})
    assert r.status_code == 201, r.content
    preview = r.json()
    assert preview["status"] == "pending" and preview["number"] is None
    assert preview["counts"] == {"unchanged": 0, "updated": 1, "answer_changed": 1, "new": 1, "removed": 1}
    assert preview["overwritten_edits"] == 1
    assert [c["number"] for c in preview["cards"]["answer_changed"]] == [3]
    assert preview["cards"]["new"][0]["number"] == 4 and "Nova." in preview["cards"]["new"][0]["excerpt"]
    assert preview["cards"]["removed"][0]["uid"] == deck.questions.get(number=2).uid
    # nothing changed yet
    assert deck.questions.get(number=1).stem == "Edited in the app" and not deck.questions.get(number=2).removed
    assert deck.questions.count() == 3

    # another owner can't see, apply, cancel or download it; a student has no teacher's area
    vid = preview["id"]
    assert bia.get(url).status_code == 404
    assert bia.post(f"{url}/{vid}/apply").status_code == 404
    assert bia.delete(f"{url}/{vid}").status_code == 404
    assert bia.get(f"{url}/{vid}/package").status_code == 404
    assert client_for(users["stu"]).get(url).status_code == 404
    # ana can't reach bia's deck's history either
    assert ana.get(f"/api/teaching/decks/{decks['bia'].pk}/versions").status_code == 404

    # cancelled: gone, with its file
    stored = deck.versions.get(pk=vid).package
    package = settings.INGEST_DATA_DIR / stored
    assert stored.startswith("flashcards/anki_cards/packages/") and package.is_file()
    assert ana.delete(f"{url}/{vid}").status_code == 204
    assert not package.exists() and [v["number"] for v in ana.get(url).json()] == [1]

    # a second preview replaces the first; applied, it's version 2
    first_preview = ana.post(url, {"file": apkg(tmp_path, changed), "rights": "true"}).json()["id"]
    vid = ana.post(url, {"file": apkg(tmp_path, changed), "rights": "true"}).json()["id"]
    assert [v["id"] for v in ana.get(url).json()] == [vid, first["id"]]
    assert ana.post(f"{url}/{first_preview}/apply").status_code == 404
    r = ana.post(f"{url}/{vid}/apply")
    assert r.status_code == 200, r.content
    assert deck.questions.get(number=2).removed and deck.questions.get(number=4)
    history = ana.get(url).json()
    assert [(v["number"], v["status"]) for v in history] == [(2, "applied"), (1, "applied")]
    assert history[0]["counts"]["answer_changed"] == 1 and history[0]["cards"] == {
        "updated": [], "answer_changed": [], "new": [], "removed": []}
    assert ana.post(f"{url}/{vid}/apply").json() == {"detail": "This version was already applied."}
    assert ana.delete(f"{url}/{vid}").status_code == 422

    # the package can be downloaded (the backfilled first version of an older deck has none)
    r = ana.get(f"{url}/{vid}/package")
    assert r.status_code == 200 and r["Content-Disposition"].endswith(f'{deck.edition}-v2.apkg"')
    assert b"".join(r.streaming_content)[:2] == b"PK"

    # a preview made before another version was applied is refused
    stale = ana.post(url, {"file": apkg(tmp_path), "rights": "true"}).json()["id"]
    from content.models import DeckVersion
    DeckVersion.objects.create(edition=deck, number=3, status="applied")
    assert ana.post(f"{url}/{stale}/apply", HTTP_ACCEPT_LANGUAGE="pt-BR").json() == {
        "detail": "Outra versão foi aplicada depois desta conferência: envie esta de novo."}

    # one click: uploaded and applied at once (the stale preview is dropped)
    r = ana.post(url, {"file": apkg(tmp_path, [*changed, NOTE_2]), "rights": "true", "apply": "true"})
    assert r.status_code == 201, r.content
    assert (r.json()["status"], r.json()["number"], r.json()["counts"]["new"]) == ("applied", 4, 1)
    assert not deck.versions.filter(status="pending").exists() and not deck.questions.get(number=2).removed
