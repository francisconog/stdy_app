"""Security events and alerts (security #10): logins and failed logins, refused attempts, account changes, role
changes, access given and revoked, uploads; alerts by e-mail at most once an hour per kind; server errors e-mailed
without the request's headers, cookies or body; events read-only, for admins only; pruned after six months."""
import json
from datetime import timedelta

import pytest
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client, RequestFactory
from django.utils import timezone

from audit import alerts
from audit.events import client_ip
from audit.models import Event, Kind
from content.models import AccessGrant
from tests.test_access import User, apkg, client_for, world  # noqa: F401 (world is a fixture)

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _alerts(settings):
    """Alerts go to an address, through the test outbox; each test starts with none sent."""
    settings.ADMINS = ["ops@example.com"]
    settings.MAILERS = {"default": {"BACKEND": "django.core.mail.backends.locmem.EmailBackend"}}
    alerts._sent_here.clear()
    yield
    alerts._sent_here.clear()


def login(client, username, password, forwarded=None):
    extra = {"HTTP_X_FORWARDED_FOR": forwarded} if forwarded else {}
    return client.post("/api/auth/login", json.dumps({"username": username, "password": password}),
                       content_type="application/json", **extra)


def events(kind):
    return list(Event.objects.filter(kind=kind).order_by("at", "pk"))


def test_logins_are_recorded_with_the_clients_address(settings):
    settings.NINJA_NUM_PROXIES = 2  # deploy/: Caddy, then the stack's nginx
    user = User.objects.create_user("u", password="right-password")
    c = Client()
    assert login(c, "u", "wrong", "10.9.9.9, 203.0.113.9, 172.18.0.5").status_code == 400
    assert login(c, "u", "right-password", "203.0.113.9, 172.18.0.5").status_code == 200
    c.post("/api/auth/logout")
    failed, ok, out = events(Kind.LOGIN_FAILED), events(Kind.LOGIN), events(Kind.LOGOUT)
    assert [(e.username, e.user_id, e.ip, e.detail) for e in failed] == [("u", None, "203.0.113.9", {"via": "app"})]
    assert [(e.username, e.user_id, e.ip) for e in ok] == [("u", user.pk, "203.0.113.9")]
    assert [e.user_id for e in out] == [user.pk]
    assert "wrong" not in json.dumps([e.detail for e in Event.objects.all()])  # never a password

    Client().post("/admin/login/", {"username": "u", "password": "nope"})
    assert events(Kind.LOGIN_FAILED)[-1].detail == {"via": "admin"}
    assert mail.outbox == []  # a few failures are no alert


def test_client_address_is_never_garbage(settings):
    settings.NINJA_NUM_PROXIES = 1
    request = RequestFactory().get("/", HTTP_X_FORWARDED_FOR="'; drop table x; --", REMOTE_ADDR="10.0.0.1")
    assert client_ip(request) is None
    settings.NINJA_NUM_PROXIES = 0
    assert client_ip(request) == "10.0.0.1"


def test_many_failed_logins_on_one_account_alert_once(settings):
    settings.NINJA_NUM_PROXIES = 1
    User.objects.create_user("target", password="right-password")
    c = Client()
    for i in range(alerts.FAILURES_PER_USERNAME + 3):  # a new address each time: under the throttle
        assert login(c, "target", "guess", f"198.51.100.{i}").status_code == 400
    assert len(mail.outbox) == 1
    message = mail.outbox[0]
    assert message.to == ["ops@example.com"] and "failed logins as target" in message.subject
    assert len(events(Kind.ALERT)) == 1


def test_a_throttled_login_alerts_once_and_is_recorded_once_a_minute():
    User.objects.create_user("u", password="right-password")
    c = Client()
    codes = [login(c, "u", "guess").status_code for _ in range(14)]
    assert codes[10:] == [429] * 4
    assert len(events(Kind.THROTTLED)) == 1 and events(Kind.THROTTLED)[0].detail == {"path": "/api/auth/login"}
    assert [m.subject for m in mail.outbox] == ["[stdy development] 10 failed logins as u",  # the 10th
                                                "[stdy development] Too many login attempts from 127.0.0.1"]


def test_account_changes_are_recorded_without_the_values():
    user = User.objects.create_user("u", password="old-password-123", email="old@example.com")
    c = client_for(user)
    post = lambda url, body: c.post(url, json.dumps(body), content_type="application/json")  # noqa: E731
    assert post("/api/me/email", {"email": "new@example.com", "password": "nope"}).status_code == 400
    assert post("/api/me/email", {"email": "new@example.com", "password": "old-password-123"}).status_code == 200
    assert post("/api/me/password", {"current_password": "nope", "new_password": "N3w-passphrase!"}).status_code == 400
    assert post("/api/me/password", {"current_password": "old-password-123",
                                     "new_password": "N3w-passphrase!"}).status_code == 204
    kinds = [e.kind for e in Event.objects.exclude(kind=Kind.LOGIN).order_by("at", "pk")]
    assert kinds == [Kind.PASSWORD_CHECK_FAILED, Kind.EMAIL_CHANGED, Kind.PASSWORD_CHECK_FAILED,
                     Kind.PASSWORD_CHANGED]
    text = json.dumps([e.detail for e in Event.objects.all()])
    assert "example.com" not in text and "passphrase" not in text and "old-password" not in text


def test_a_new_admin_sets_off_an_alert_every_time():
    user = User.objects.create_user("someone")
    assert events(Kind.ROLE_CHANGED) == []  # a new student
    user.role = "owner"
    user.save()
    user.role = "admin"
    user.save()
    user.save(update_fields=["last_login"])  # no change, no event
    assert [e.detail for e in events(Kind.ROLE_CHANGED)] == [{"before": "student", "after": "owner"},
                                                            {"before": "owner", "after": "admin"}]
    User.objects.create_user("other", role="admin")
    assert [m.subject for m in mail.outbox] == ["[stdy development] someone is now an admin",
                                                "[stdy development] other is now an admin"]


def test_access_and_uploads_are_recorded(world, tmp_path):
    users, decks, _ = world
    mail.outbox.clear()  # the fixture's admin account set one off
    ana, admin = client_for(users["ana"]), client_for(users["admin"])
    r = ana.post("/api/teaching/students", json.dumps({"student": "stu", "level": 2}),
                 content_type="application/json")
    assert r.status_code == 201
    grant = AccessGrant.objects.get(user=users["stu"], teacher=users["ana"])
    admin.post("/admin/content/accessgrant/", {"action": "revoke", "_selected_action": [grant.pk]})
    given, revoked = events(Kind.GRANT_GIVEN), events(Kind.GRANT_REVOKED)
    assert [(e.username, e.detail["student"], e.detail["catalog"], e.detail["level"], e.detail["via"])
            for e in given] == [("ana", "stu", users["ana"].pk, 2, "teacher's area")]
    assert [(e.username, e.detail["grant"], e.detail["via"]) for e in revoked] == [("admin", grant.pk, "admin")]

    r = ana.post("/api/teaching/decks", {"file": apkg(tmp_path), "title": "Criminologia", "rights": "true"})
    assert r.status_code == 201
    bad = ana.post("/api/teaching/decks", {"file": SimpleUploadedFile("x.apkg", b"not a zip"), "rights": "true"})
    assert bad.status_code == 422
    r = ana.post("/admin/content/examedition/upload/", {"title": "Outro", "file": apkg(tmp_path), "rights": "on"})
    assert r.status_code == 302
    uploaded = events(Kind.DECK_UPLOADED)
    assert [(e.username, e.detail["cards"], e.detail["created"], e.detail["file"], e.detail["via"])
            for e in uploaded] == [("ana", 3, True, "Criminologia.apkg", "teacher's area"),
                                   ("ana", 3, True, "Criminologia.apkg", "admin")]
    [rejected] = events(Kind.UPLOAD_REJECTED)
    assert rejected.detail["file"] == "x.apkg" and "not an Anki package" in rejected.detail["reason"]

    deck = uploaded[0].detail["deck"]
    r = ana.post(f"/api/teaching/decks/{deck}/versions", {"file": apkg(tmp_path), "rights": "true"})
    ana.post(f"/api/teaching/decks/{deck}/versions/{r.json()['id']}/apply")
    assert [e.detail["version"] for e in events(Kind.VERSION_UPLOADED)] == [r.json()["id"]]
    assert [e.detail["version"] for e in events(Kind.VERSION_APPLIED)] == [r.json()["id"]]
    assert mail.outbox == []


def test_grant_access_command_is_recorded(world):
    users, decks, _ = world
    call_command("grant_access", "--user", "stu", "--exam", "anki_cards", "--edition", "penal")
    [event] = events(Kind.GRANT_GIVEN)
    assert (event.user_id, event.detail["student"], event.detail["via"]) == (None, "stu", "grant_access")


def test_events_are_for_admins_and_read_only(world):
    users, _, _ = world
    event = Event.objects.create(kind=Kind.LOGIN, username="stu")
    admin = client_for(users["admin"])
    assert admin.get("/admin/audit/event/").status_code == 200
    assert admin.get("/admin/audit/event/?ip=203.0.113.9").status_code == 200  # the alerts' links
    assert admin.get(f"/admin/audit/event/{event.pk}/change/").status_code == 200  # view only
    assert admin.get("/admin/audit/event/add/").status_code == 403
    assert admin.post(f"/admin/audit/event/{event.pk}/delete/", {"post": "yes"}).status_code == 403
    admin.post(f"/admin/audit/event/{event.pk}/change/", {"username": "someone-else"})
    event.refresh_from_db()
    assert event.username == "stu"
    assert client_for(users["ana"]).get("/admin/audit/event/").status_code == 403  # owners: no
    assert client_for(users["stu"]).get("/admin/audit/event/").status_code == 302  # students: the login page


def test_server_errors_are_emailed_once_an_hour_without_the_request(world, monkeypatch):
    users, _, _ = world

    def broken(deck):
        raise RuntimeError("something broke")

    monkeypatch.setattr("teaching.api.deck_out", broken)
    mail.outbox.clear()  # the fixture's admin account set one off
    ana = client_for(users["ana"])
    ana.raise_request_exception = False
    session = ana.cookies["sessionid"].value
    for _ in range(3):
        assert ana.get("/api/teaching/decks", HTTP_X_SECRET="secret-header").status_code == 500
    assert len(mail.outbox) == 1
    message = mail.outbox[0]
    assert message.subject == "[stdy development] Error: RuntimeError: something broke"
    assert "GET /api/teaching/decks" in message.body and f"Account id: {users['ana'].pk}" in message.body
    assert "RuntimeError: something broke" in message.body and "teaching/api.py" in message.body
    assert session not in message.body and "secret-header" not in message.body


def test_old_events_are_pruned():
    old = Event.objects.create(kind=Kind.LOGIN, username="old")
    Event.objects.filter(pk=old.pk).update(at=timezone.now() - timedelta(days=200))
    Event.objects.create(kind=Kind.LOGIN, username="recent")
    call_command("prune_events")
    assert list(Event.objects.values_list("username", flat=True)) == ["recent"]
