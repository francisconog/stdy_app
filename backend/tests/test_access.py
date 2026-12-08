"""Roles and access: who sees which questions (API, media, sessions), what content owners can do in the admin
(their own decks only; give access, never revoke it), deck uploads, and the login throttle. Every "can't"
here is an IDOR or privilege check: see docs/security.md."""
import json
import zipfile
from datetime import timedelta
from io import BytesIO

import pytest
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.utils import timezone

from content.decks import UploadError, check_package
from content.models import (AccessGrant, DeckStatus, Exam, ExamEdition, Figure, ItemType, License, Question)
from tests.test_anki_cards import NOTES, PNG, make_apkg

pytestmark = pytest.mark.django_db
User = get_user_model()


def deck(exam: Exam, name: str, owner=None, license=License.SELLABLE, status=DeckStatus.PUBLISHED, cards=2):
    edition = ExamEdition.objects.create(exam=exam, edition=name, title=name.title(), owner=owner, license=license,
                                         status=status)
    for n in range(1, cards + 1):
        Question.objects.create(uid=f"{exam.slug}-{name}-{n:03d}", edition=edition, number=n, stem=f"Card {n}",
                                alternatives=[{"letter": "A", "text": "Certo"}, {"letter": "B", "text": "Errado"}],
                                answer="A")
    return edition


@pytest.fixture
def world(settings, tmp_path):
    """Two owners with a deck each, a private exam of the platform, and a student."""
    settings.MEDIA_ROOT = tmp_path / "media"
    settings.INGEST_DATA_DIR = tmp_path / "data"
    users = {"admin": User.objects.create_user("admin", password="pw", role="admin"),
             "ana": User.objects.create_user("ana", password="pw", role="owner", email="ana@example.com"),
             "bia": User.objects.create_user("bia", password="pw", role="owner"),
             "stu": User.objects.create_user("stu", password="pw", email="stu@example.com")}
    cards = Exam.objects.create(slug="anki_cards", title="Flashcards", language="pt", item_type=ItemType.FLASHCARD)
    gre = Exam.objects.create(slug="gre_math", title="GRE", language="en")
    decks = {"ana": deck(cards, "penal", users["ana"]), "bia": deck(cards, "civil", users["bia"]),
             "gre": deck(gre, "gr0568", license=License.PRIVATE)}
    q = decks["ana"].questions.first()
    figure = Figure(question=q, ref="media/penal/fig.png")
    figure.file.save("fig.png", ContentFile(PNG))
    return users, decks, figure


def visible(user) -> set[str]:
    return set(Question.objects.visible_to(user).values_list("edition__edition", flat=True))


def client_for(user) -> Client:
    c = Client()
    c.force_login(user)
    return c


# --- roles -------------------------------------------------------------------------------------------
def test_role_decides_admin_access():
    owner = User.objects.create_user("o", role="owner")
    student = User.objects.create_user("s")
    assert (owner.is_staff, owner.is_superuser, student.is_staff, student.is_superuser) == (True, False, False, False)
    owner.role = "student"
    owner.save(update_fields=["role"])
    owner.refresh_from_db()
    assert not owner.is_staff  # demoted: no admin access, even with update_fields
    boss = User.objects.create_superuser("boss", "b@example.com", "pw")
    assert boss.role == "admin" and boss.is_superuser and boss.is_staff
    assert not User.objects.create_user("x", is_superuser=True, is_staff=True).is_superuser  # flags alone don't count


# --- who sees what -----------------------------------------------------------------------------------
def test_visibility(world):
    users, decks, _ = world
    assert visible(users["admin"]) == {"penal", "civil", "gr0568"}
    assert visible(users["ana"]) == {"penal"}  # her own deck only
    assert visible(users["stu"]) == set()  # nothing without access (not even shareable content)

    grant = AccessGrant.objects.create(user=users["stu"], edition=decks["ana"])
    assert visible(users["stu"]) == {"penal"}
    ExamEdition.objects.filter(pk=decks["ana"].pk).update(status=DeckStatus.ARCHIVED)
    assert visible(users["stu"]) == {"penal"}  # archived: who has access keeps it
    ExamEdition.objects.filter(pk=decks["ana"].pk).update(status=DeckStatus.DRAFT)
    assert visible(users["stu"]) == {"penal"}  # back to draft after being published: its students keep it
    ExamEdition.objects.filter(pk=decks["ana"].pk).update(published_at=None)
    assert visible(users["stu"]) == set()  # a draft never published: owner only
    ExamEdition.objects.filter(pk=decks["ana"].pk).update(status=DeckStatus.PUBLISHED, published_at=timezone.now())

    AccessGrant.objects.filter(pk=grant.pk).update(expires_at=timezone.now() - timedelta(minutes=1))
    assert visible(users["stu"]) == set()  # expired
    AccessGrant.objects.filter(pk=grant.pk).update(expires_at=None, revoked_at=timezone.now())
    assert visible(users["stu"]) == set()  # revoked

    AccessGrant.objects.create(user=users["stu"], edition=decks["gre"])
    assert visible(users["stu"]) == set()  # a grant never unlocks private content
    AccessGrant.objects.create(user=users["bia"], edition=decks["ana"])
    assert visible(users["bia"]) == {"civil", "penal"}  # an owner can be a student of another deck

    users["ana"].is_active = False
    users["ana"].save()
    assert visible(users["ana"]) == set()  # deactivated: nothing


def test_a_catalog_grant_opens_every_deck_of_its_teacher(world):
    """A subscription to a teacher's catalog, like a streaming catalog: every deck she owns, decks published later
    included; never another teacher's, a draft never published or private content; an archived deck only for
    those who studied it."""
    users, decks, _ = world
    stu, ana = users["stu"], users["ana"]
    grant = AccessGrant.objects.create(user=stu, teacher=ana, level=AccessGrant.Level.SCHEDULES)
    assert visible(stu) == {"penal"}
    cards = Exam.objects.get(slug="anki_cards")
    later = deck(cards, "processo", ana)  # published after the subscription
    draft = deck(cards, "rascunho", ana, status=DeckStatus.DRAFT)
    deck(cards, "segredo", ana, license=License.PRIVATE)
    assert visible(stu) == {"penal", "processo"}
    draft.status = DeckStatus.PUBLISHED
    draft.save()
    assert visible(stu) == {"penal", "processo", "rascunho"}

    # archived: kept by a subscriber who answered one of its cards, not shown to the others
    from study.models import Attempt
    ExamEdition.objects.filter(pk__in=[decks["ana"].pk, later.pk]).update(status=DeckStatus.ARCHIVED)
    Attempt.objects.create(user=stu, question=decks["ana"].questions.first(), response="A", is_correct=True)
    assert visible(stu) == {"penal", "rascunho"}
    newcomer = User.objects.create_user("newcomer", password="pw")
    AccessGrant.objects.create(user=newcomer, teacher=ana)
    assert visible(newcomer) == {"rascunho"}
    AccessGrant.objects.create(user=newcomer, edition=later)  # a deck's own grant keeps the old rule
    assert visible(newcomer) == {"rascunho", "processo"}

    AccessGrant.objects.filter(pk=grant.pk).update(expires_at=timezone.now() - timedelta(minutes=1))
    assert visible(stu) == set()  # expired
    AccessGrant.objects.filter(pk=grant.pk).update(expires_at=None, revoked_at=timezone.now())
    assert visible(stu) == set()  # revoked


def test_a_grant_is_to_one_deck_or_one_catalog(world):
    from django.db import IntegrityError, transaction
    users, decks, _ = world
    stu, ana = users["stu"], users["ana"]
    for bad in ({}, {"edition": decks["ana"], "teacher": ana},
                {"edition": decks["ana"], "level": AccessGrant.Level.MATERIALS},  # a deck is flashcards only
                {"teacher": ana, "source": AccessGrant.Source.TESTING}):  # testing access is per deck
        with pytest.raises(IntegrityError), transaction.atomic():
            AccessGrant.objects.create(user=stu, **bad)


def test_grant_access_gives_a_catalog(world):
    from django.core.management import CommandError, call_command
    users, _, _ = world
    call_command("grant_access", user="stu", catalog="ana", level=2)
    grant = AccessGrant.objects.get(user=users["stu"])
    assert (grant.teacher, grant.level, grant.edition) == (users["ana"], 2, None)
    call_command("grant_access", user="stu", catalog="ana")  # already above: nothing new
    assert AccessGrant.objects.count() == 1
    with pytest.raises(CommandError):
        call_command("grant_access", user="stu", catalog="stu")  # not a content owner
    with pytest.raises(CommandError):
        call_command("grant_access", user="stu", exam=["anki_cards"], level=2)  # a deck is flashcards only


def test_api_hides_other_decks(world):
    users, decks, _ = world
    ana, stu = client_for(users["ana"]), client_for(users["stu"])
    civil = decks["bia"].questions.first().uid
    assert ana.get(f"/api/questions/{civil}").status_code == 404
    assert ana.get(f"/api/questions/{civil}/explanation").status_code == 404
    assert stu.get("/api/questions").json()["count"] == 0
    assert [e["slug"] for e in ana.get("/api/exams").json()] == ["anki_cards"]
    assert ana.get("/api/exams").json()[0]["editions"][0]["title"] == "Penal"


def test_default_explanation_is_edited_by_the_decks_owner(world):
    users, decks, _ = world
    penal = decks["ana"].questions.first()
    assert penal.can_edit_explanation(users["ana"]) and penal.can_edit_explanation(users["admin"])
    assert not penal.can_edit_explanation(users["bia"]) and not penal.can_edit_explanation(users["stu"])
    AccessGrant.objects.create(user=users["stu"], edition=decks["ana"])
    r = client_for(users["stu"]).put(f"/api/questions/{penal.uid}/explanation", json.dumps({"text": "x"}),
                                     content_type="application/json")
    assert r.status_code == 403


def test_media_needs_access_to_its_question(world):
    users, decks, figure = world
    url = figure.file.url
    assert url == "/media/questions/anki_cards/penal/fig.png"
    assert Client().get(url).status_code == 404  # logged out
    assert client_for(users["stu"]).get(url).status_code == 404  # no access
    assert client_for(users["bia"]).get(url).status_code == 404  # another owner
    r = client_for(users["ana"]).get(url)
    assert r.status_code == 200 and b"".join(r.streaming_content) == PNG
    assert "sandbox" in r["Content-Security-Policy"] and r["Cache-Control"].startswith("private")
    AccessGrant.objects.create(user=users["stu"], edition=decks["ana"])
    assert client_for(users["stu"]).get(url).status_code == 200
    admin = client_for(users["admin"])
    for path in ("/media/questions/anki_cards/penal/other.png", "/media/../config/settings.py",
                 "/media/%2e%2e/%2e%2e/.env"):
        assert admin.get(path).status_code == 404  # only files stored on a figure are served


# --- the admin, as a content owner ---------------------------------------------------------------------
def test_owner_admin_shows_only_their_decks(world):
    users, decks, _ = world
    ana = client_for(users["ana"])
    index = ana.get("/admin/").content.decode()
    assert "Decks" in index and "Users" not in index and "Subjects" not in index
    assert ana.get("/admin/accounts/user/").status_code == 403  # can't touch accounts (yours included)
    assert ana.get(f"/admin/accounts/user/{users['admin'].pk}/change/").status_code == 403
    assert ana.get("/admin/study/attempt/").status_code == 403

    listing = ana.get("/admin/content/examedition/").content.decode()
    assert "Penal" in listing and "Civil" not in listing and "gr0568" not in listing
    other = ana.get(f"/admin/content/examedition/{decks['bia'].pk}/change/")
    assert other.status_code == 302  # "doesn't exist": redirected to the admin index
    assert ana.get(f"/admin/content/question/{decks['bia'].questions.first().pk}/change/").status_code == 302
    assert ana.get(f"/admin/content/examedition/{decks['bia'].pk}/delete/").status_code in (302, 403)
    assert ana.get(f"/admin/content/examedition/{decks['ana'].pk}/delete/").status_code == 403

    # her deck: title and status only; owner and license stay
    r = ana.post(f"/admin/content/examedition/{decks['ana'].pk}/change/",
                 {"title": "Direito Penal", "status": "archived", "owner": users["bia"].pk, "license": "private"})
    assert r.status_code == 302
    decks["ana"].refresh_from_db()
    assert (decks["ana"].title, decks["ana"].status) == ("Direito Penal", "archived")
    assert (decks["ana"].owner, decks["ana"].license) == (users["ana"], License.SELLABLE)


def test_owner_can_give_access_but_not_revoke_it(world):
    users, decks, _ = world
    ana = client_for(users["ana"])
    r = ana.post("/admin/content/accessgrant/add/", {"student": "stu@example.com", "edition": decks["ana"].pk})
    assert r.status_code == 302
    grant = AccessGrant.objects.get()
    assert (grant.user, grant.edition, grant.granted_by) == (users["stu"], decks["ana"], users["ana"])

    # not for another owner's deck, not for unknown people
    r = ana.post("/admin/content/accessgrant/add/", {"student": "stu", "edition": decks["bia"].pk})
    assert r.status_code == 200 and AccessGrant.objects.count() == 1  # form error: not one of her decks
    r = ana.post("/admin/content/accessgrant/add/", {"student": "nobody", "edition": decks["ana"].pk})
    assert "No active account" in r.content.decode()

    # no deck: her catalog, at a level; a deck with a level above flashcards is refused
    r = ana.post("/admin/content/accessgrant/add/", {"student": "stu", "edition": decks["ana"].pk, "level": 2})
    assert "flashcards only" in r.content.decode()
    r = ana.post("/admin/content/accessgrant/add/", {"student": "stu", "level": 2})
    assert r.status_code == 302
    catalog = AccessGrant.objects.get(teacher__isnull=False)
    assert (catalog.user, catalog.teacher, catalog.level, catalog.granted_by) == (users["stu"], users["ana"], 2,
                                                                                users["ana"])
    r = ana.post("/admin/content/accessgrant/add/", {"student": "stu", "level": 1})
    assert "already has your catalog" in r.content.decode()
    assert client_for(users["bia"]).get("/admin/content/accessgrant/").context["cl"].result_count == 0
    catalog.delete()

    # her grants are searched by username, never by e-mail: she doesn't see students' addresses
    def found(client, q):
        return client.get("/admin/content/accessgrant/", {"q": q}).context["cl"].result_count
    assert (found(ana, "stu"), found(ana, "stu@example.com")) == (1, 0)
    assert found(client_for(users["admin"]), "stu@example.com") == 1

    # revoking, editing or deleting a grant: admins only
    assert ana.post(f"/admin/content/accessgrant/{grant.pk}/change/", {"revoked_at_0": "2026-01-01"}).status_code == 403
    assert ana.post(f"/admin/content/accessgrant/{grant.pk}/delete/", {"post": "yes"}).status_code == 403
    r = ana.post("/admin/content/accessgrant/", {"action": "revoke", "_selected_action": [grant.pk]})
    grant.refresh_from_db()
    assert grant.revoked_at is None
    # a deck with students may go back to draft: they keep it, marked as being revised
    r = ana.post(f"/admin/content/examedition/{decks['ana'].pk}/change/", {"title": "Penal", "status": "draft"})
    assert r.status_code == 302
    decks["ana"].refresh_from_db()
    assert decks["ana"].in_revision and visible(users["stu"]) == {"penal"}
    ExamEdition.objects.filter(pk=decks["ana"].pk).update(status=DeckStatus.PUBLISHED)

    admin = client_for(users["admin"])
    admin.post("/admin/content/accessgrant/", {"action": "revoke", "_selected_action": [grant.pk]})
    grant.refresh_from_db()
    assert grant.revoked_at is not None and grant.revoked_by == users["admin"]
    assert visible(users["stu"]) == set()


def test_revoking_in_the_edit_form_says_who_did_it(world):
    users, decks, _ = world
    grant = AccessGrant.objects.create(user=users["stu"], edition=decks["ana"])
    admin = client_for(users["admin"])
    form = {"user": users["stu"].pk, "edition": decks["ana"].pk, "teacher": "", "level": 1, "source": "manual",
            "expires_at_0": "", "expires_at_1": "", "revoked_at_0": "2026-01-01", "revoked_at_1": "10:00:00"}
    assert admin.post(f"/admin/content/accessgrant/{grant.pk}/change/", form).status_code == 302
    grant.refresh_from_db()
    assert grant.revoked_at is not None and grant.revoked_by == users["admin"]
    form.update(revoked_at_0="", revoked_at_1="")  # restored: nobody revoked it
    assert admin.post(f"/admin/content/accessgrant/{grant.pk}/change/", form).status_code == 302
    grant.refresh_from_db()
    assert (grant.revoked_at, grant.revoked_by) == (None, None)


def test_students_have_no_admin(world):
    users, _, _ = world
    stu = client_for(users["stu"])
    assert stu.get("/admin/").status_code == 302  # to the admin login
    assert stu.get("/admin/content/examedition/upload/").status_code == 302


# --- uploading a deck --------------------------------------------------------------------------------
def apkg(tmp_path, notes=NOTES) -> SimpleUploadedFile:
    path = make_apkg(tmp_path / "upload.apkg", notes, {"nova defesa.png": PNG})
    return SimpleUploadedFile("Criminologia.apkg", path.read_bytes())


def test_owner_uploads_a_deck(world, tmp_path):
    users, decks, _ = world
    ana = client_for(users["ana"])
    r = ana.post("/admin/content/examedition/upload/",
                 {"title": "Criminologia", "file": apkg(tmp_path), "rights": "on"})
    assert r.status_code == 302, r.content.decode()[:2000]
    new = ExamEdition.objects.get(exam_id="anki_cards", title="Criminologia")
    assert (new.edition, new.owner, new.status, new.license) == ("criminologia", users["ana"], DeckStatus.DRAFT,
                                                                 License.SELLABLE)
    assert new.questions.count() == 3 and not new.questions.filter(label__isnull=False).exists()  # no subjects
    assert Exam.objects.get(slug="anki_cards").item_type == ItemType.FLASHCARD
    card = new.questions.get(number=3)
    assert client_for(users["ana"]).get(card.figures.get().file.url).status_code == 200
    AccessGrant.objects.create(user=users["stu"], edition=new)
    assert "criminologia" not in visible(users["stu"])  # a draft until she publishes it

    # a new version of the same deck: same edition, numbers kept
    first_uid = new.questions.get(number=1).uid
    r = ana.post("/admin/content/examedition/upload/", {"deck": new.pk, "file": apkg(tmp_path), "rights": "on"})
    assert r.status_code == 302
    assert ExamEdition.objects.filter(exam_id="anki_cards", title="Criminologia").count() == 1
    assert new.questions.get(number=1).uid == first_uid

    # not into another owner's deck
    r = ana.post("/admin/content/examedition/upload/", {"deck": decks["bia"].pk, "file": apkg(tmp_path),
                                                        "rights": "on"})
    assert r.status_code == 200 and decks["bia"].questions.count() == 2
    # the rights box is required
    r = ana.post("/admin/content/examedition/upload/", {"title": "X", "file": apkg(tmp_path)})
    assert r.status_code == 200 and not ExamEdition.objects.filter(title="X").exists()


def test_upload_rejects_bad_files(world, tmp_path):
    users, _, _ = world
    ana = client_for(users["ana"])
    r = ana.post("/admin/content/examedition/upload/",
                 {"title": "T", "file": SimpleUploadedFile("deck.apkg", b"not a zip"), "rights": "on"})
    assert r.status_code == 200 and "not an Anki package" in r.content.decode()
    r = ana.post("/admin/content/examedition/upload/",
                 {"title": "T", "file": SimpleUploadedFile("deck.exe", b"MZ"), "rights": "on"})
    assert "Upload an Anki package" in r.content.decode()

    bomb = BytesIO()
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("collection.anki21", b"\0" * 50_000_000)
    path = tmp_path / "bomb.apkg"
    path.write_bytes(bomb.getvalue())
    with pytest.raises(UploadError, match="suspiciously compressed"):
        check_package(path)


# --- login and API docs ------------------------------------------------------------------------------
def test_login_is_throttled(settings):
    User.objects.create_user("u", password="right-password")
    c = Client()
    statuses = [c.post("/api/auth/login", json.dumps({"username": "u", "password": "wrong"}),
                       content_type="application/json").status_code for _ in range(12)]
    assert statuses[:10] == [400] * 10 and statuses[10:] == [429, 429]


def test_login_throttle_ignores_a_forged_forwarded_for(settings):
    """A new X-Forwarded-For on every attempt doesn't reset the count (it did while NINJA_NUM_PROXIES was unset)."""
    User.objects.create_user("u", password="right-password")
    c = Client()

    def attempt(i, forwarded):
        return c.post("/api/auth/login", json.dumps({"username": "u", "password": "wrong"}),
                      content_type="application/json", HTTP_X_FORWARDED_FOR=forwarded.format(i=i)).status_code

    settings.NINJA_NUM_PROXIES = 0  # development: REMOTE_ADDR, the header ignored
    assert [attempt(i, "10.0.0.{i}") for i in range(12)][10:] == [429, 429]
    from django.core.cache import cache
    cache.clear()
    settings.NINJA_NUM_PROXIES = 1  # behind nginx: the address nginx appended, after whatever the client sent
    assert [attempt(i, "10.0.0.{i}, 203.0.113.7") for i in range(12)][10:] == [429, 429]
    cache.clear()
    assert attempt(0, "203.0.113.8") == 400  # another client still gets in
    cache.clear()
    # staging and production (deploy/): Caddy writes the client's address, the stack's nginx appends Caddy's
    settings.NINJA_NUM_PROXIES = 2
    assert [attempt(i, "10.0.0.{i}, 203.0.113.7, 172.18.0.5") for i in range(12)][10:] == [429, 429]
    cache.clear()
    assert attempt(0, "203.0.113.8, 172.18.0.5") == 400


def test_api_docs_are_for_admins(world):
    users, _, _ = world
    for path in ("/api/docs", "/api/openapi.json"):
        assert Client().get(path).status_code == 302
        assert client_for(users["ana"]).get(path).status_code == 302
        assert client_for(users["admin"]).get(path).status_code == 200


# --- the two sections: Exams and Flashcards --------------------------------------------------------------
def test_sections_split_by_item_type(world):
    users, decks, _ = world
    admin = client_for(users["admin"])
    assert {e["slug"]: e["item_type"] for e in admin.get("/api/exams").json()} == {"anki_cards": "flashcard",
                                                                                   "gre_math": "question"}
    assert admin.get("/api/questions?type=flashcard").json()["count"] == 4
    assert admin.get("/api/questions?type=question").json()["count"] == 2
    session = admin.post("/api/study/sessions", json.dumps({"filters": {"type": "flashcard"}}),
                         content_type="application/json").json()
    assert session["filters"] == {"type": "flashcard"}
    assert admin.get(f"/api/study/sessions/{session['id']}/next").json()["uid"].startswith("anki_cards-")
    assert [e["slug"] for e in client_for(users["ana"]).get("/api/exams").json()] == ["anki_cards"]  # no Exams section


def test_decks_show_what_is_due(world):
    import fsrs

    from study import services

    users, decks, _ = world
    assert services.decks(users["stu"]) == []  # no access, no decks
    [penal] = services.decks(users["ana"])
    assert (penal.title, penal.cards, penal.new, penal.due, penal.next_due) == ("Penal", 2, 2, 0, None)
    t = timezone.now()
    card = decks["ana"].questions.first()
    services.record_attempt(users["ana"], card, "A", now=t, rating=fsrs.Rating.Good)  # back in 10 minutes
    [penal] = services.decks(users["ana"], now=t + timedelta(minutes=1))
    assert (penal.new, penal.due, penal.next_due) == (1, 0, t + timedelta(minutes=10))
    [penal] = services.decks(users["ana"], now=t + timedelta(minutes=11))
    assert (penal.due, penal.learning) == (1, 1)
    assert [d["title"] for d in client_for(users["ana"]).get("/api/study/decks").json()] == ["Penal"]


def test_upload_without_a_title_uses_the_decks_name(world, tmp_path):
    users, _, _ = world
    r = client_for(users["ana"]).post("/admin/content/examedition/upload/", {"file": apkg(tmp_path), "rights": "on"})
    assert r.status_code == 302
    assert ExamEdition.objects.filter(exam_id="anki_cards", title="Criminologia", edition="criminologia").exists()


# --- exam boards -------------------------------------------------------------------------------------
def test_exam_boards(world):
    from content.models import ExamBoard

    users, decks, _ = world
    ets = ExamBoard.objects.create(slug="ets", name="ETS")
    cebraspe = ExamBoard.objects.create(slug="cebraspe", name="Cebraspe")
    Exam.objects.filter(slug="gre_math").update(board=ets)
    ExamEdition.objects.filter(pk=decks["ana"].pk).update(board=cebraspe)  # an edition's own board wins
    admin = client_for(users["admin"])
    exams = {e["slug"]: e for e in admin.get("/api/exams").json()}
    assert exams["gre_math"]["board"]["name"] == "ETS" and exams["gre_math"]["editions"][0]["board"]["slug"] == "ets"
    assert exams["anki_cards"]["board"] is None
    assert {e["edition"]: (e["board"] or {}).get("slug") for e in exams["anki_cards"]["editions"]} == {
        "penal": "cebraspe", "civil": None}
    assert admin.get("/api/questions?board=ets").json()["count"] == 2
    assert {q["uid"][:16] for q in admin.get("/api/questions?board=cebraspe").json()["items"]} == {"anki_cards-penal"}
    q = decks["gre"].questions.first()
    assert admin.get(f"/api/questions/{q.uid}").json()["board"] == {"slug": "ets", "name": "ETS", "full_name": ""}

    # an owner may set the board of her own deck
    r = client_for(users["ana"]).post(f"/admin/content/examedition/{decks['ana'].pk}/change/",
                                      {"title": "Penal", "status": "published", "board": ""})
    assert r.status_code == 302
    decks["ana"].refresh_from_db()
    assert decks["ana"].board is None


# --- testing access ----------------------------------------------------------------------------------
def test_testing_grants_show_private_content_and_only_admins_give_them(world):
    from io import StringIO

    from django.core.management import call_command

    users, decks, _ = world
    stu = users["stu"]
    AccessGrant.objects.create(user=stu, edition=decks["gre"])
    assert visible(stu) == set()  # a normal grant: private stays hidden
    AccessGrant.objects.create(user=stu, edition=decks["gre"], source=AccessGrant.Source.TESTING)
    assert visible(stu) == {"gr0568"}
    ExamEdition.objects.filter(pk=decks["gre"].pk).update(status=DeckStatus.DRAFT, published_at=None)
    assert visible(stu) == set()  # drafts never published stay hidden
    ExamEdition.objects.filter(pk=decks["gre"].pk).update(status=DeckStatus.PUBLISHED, published_at=timezone.now())

    # owners can't give testing access: not in their form, and refused by the model
    r = client_for(users["ana"]).post("/admin/content/accessgrant/add/",
                                      {"student": "bia", "edition": decks["ana"].pk, "source": "testing"})
    assert r.status_code == 302
    assert AccessGrant.objects.get(user=users["bia"]).source == AccessGrant.Source.MANUAL
    with pytest.raises(PermissionError):
        AccessGrant.objects.create(user=users["bia"], edition=decks["ana"], source=AccessGrant.Source.TESTING,
                                   granted_by=users["ana"])

    # the command: every edition at once, idempotent
    out = StringIO()
    call_command("grant_access", "--user", "stu", "--testing", stdout=out)
    assert "2 testing grant(s) given, 1 already" in out.getvalue()
    assert visible(stu) == {"penal", "civil", "gr0568"}
    call_command("grant_access", "--user", "stu@example.com", "--exam", "anki_cards", "--edition", "civil",
                 stdout=out)
    assert AccessGrant.objects.filter(user=stu, source="manual", edition=decks["bia"]).exists()
