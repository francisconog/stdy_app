"""Setting a password through an e-mailed link (security #8): an admin creates an account without a password and
its owner sets the first one; anyone asks for a link on the login page, without learning which addresses have
accounts. How long a login lasts (security #11)."""
import json
import re
import time

import pytest
from django.contrib.sessions.backends.db import SessionStore
from django.core import mail
from django.test import Client

from accounts.models import User
from accounts.sessions import SEEN
from audit.models import Event, Kind
from brands.models import Brand

pytestmark = pytest.mark.django_db
GOOD = "a long passphrase 42"


@pytest.fixture(autouse=True)
def outbox(settings):
    settings.MAILERS = {"default": {"BACKEND": "django.core.mail.backends.locmem.EmailBackend"}}
    settings.DEFAULT_FROM_EMAIL = "app@example.com"
    mail.outbox = []


def link_in(message) -> tuple[str, str, str]:
    """(host, uid, token) of the link in an e-mail."""
    return re.search(r"http://([^/]+)/set-password/([\w-]+)/([\w-]+)", message.body).groups()


def post(client, path, body, **headers):
    return client.post(path, json.dumps(body), content_type="application/json", **headers)


def admin_add(admin: Client, **fields):
    """The admin's add form, as an admin submits it (with the inlines' empty management forms)."""
    page = admin.get("/admin/accounts/user/add/").content.decode()
    data = {"username": "", "email": "", "role": "student", "usable_password": "false", "password1": "", "password2": ""}
    for prefix in re.findall(r'name="([\w-]+)-TOTAL_FORMS"', page):
        data.update({f"{prefix}-TOTAL_FORMS": "0", f"{prefix}-INITIAL_FORMS": "0"})
    return admin.post("/admin/accounts/user/add/", {**data, **fields})


def test_an_admin_creates_an_account_and_its_owner_sets_the_password():
    Brand.objects.create(host="ana.localhost", name="Ana Cursos", accent="#8c1b28", accent_dark="#c4a77d",
                         topbar="#4c1c24")
    admin = Client(HTTP_HOST="ana.localhost")
    admin.force_login(User.objects.create_user("boss", password="pw", role="admin"))
    refused = admin_add(admin, username="nomail")
    assert refused.status_code == 200 and b"needs an e-mail" in refused.content and mail.outbox == []

    assert admin_add(admin, username="maria", email="Maria@Example.com").status_code == 302
    maria = User.objects.get(username="maria")
    assert not maria.has_usable_password()
    [message] = mail.outbox
    assert message.to == ["Maria@example.com"] and message.from_email == "Ana Cursos <app@example.com>"
    assert message.subject == "Ana Cursos: defina sua senha"  # an invitation is in Portuguese
    host, uid, token = link_in(message)
    assert host == "ana.localhost"  # the address the admin was on: the teacher's
    event = Event.objects.get(kind=Kind.PASSWORD_LINK_SENT)
    assert (event.username, event.detail["account"], event.detail["invitation"]) == ("boss", "maria", True)

    student = Client(HTTP_HOST="ana.localhost")
    assert student.get(f"/api/auth/password-link/{uid}/{token}").json() == {"username": "maria"}
    weak = post(student, "/api/auth/set-password", {"uid": uid, "token": token, "password": "123"})
    assert weak.status_code == 400 and weak.json()["detail"]  # Django's password rules
    done = post(student, "/api/auth/set-password", {"uid": uid, "token": token, "password": GOOD})
    assert done.status_code == 200 and done.json()["username"] == "maria"
    assert student.get("/api/auth/me").status_code == 200  # logged in
    assert Event.objects.filter(kind=Kind.PASSWORD_CHANGED, username="maria", detail__via="link").exists()
    # the link works once
    assert student.get(f"/api/auth/password-link/{uid}/{token}").status_code == 404
    again = post(Client(), "/api/auth/set-password", {"uid": uid, "token": token, "password": "another one 43"})
    assert again.status_code == 404
    assert Client().login(username="maria", password=GOOD)

    # the admin sends it again: to an account with a password, it's the forgotten-password e-mail
    mail.outbox = []
    admin.post("/admin/accounts/user/", {"action": "send_password_link", "_selected_action": [maria.pk]})
    assert len(mail.outbox) == 1 and "defina" not in mail.outbox[0].subject


def test_a_forgotten_password(settings):
    ana = User.objects.create_user("ana", password="old-password-123", email="ana@example.com")
    User.objects.create_user("gone", password="pw", email="gone@example.com", is_active=False)
    elsewhere = Client()
    elsewhere.force_login(ana)
    c = Client(HTTP_ACCEPT_LANGUAGE="en")
    for unknown in ("nobody@example.com", "gone@example.com", ""):
        assert post(c, "/api/auth/password-link", {"email": unknown}).status_code == 204  # the same answer
    assert mail.outbox == []
    assert post(c, "/api/auth/password-link", {"email": " ANA@example.com "}).status_code == 204
    assert post(c, "/api/auth/password-link", {"email": "ana@example.com"}).status_code == 204  # within a minute
    [message] = mail.outbox
    assert message.subject == "stdy: a new password" and "ana" in message.body  # the page's language
    host, uid, token = link_in(message)
    assert host == "testserver"
    assert post(c, "/api/auth/set-password", {"uid": uid, "token": "x" + token, "password": GOOD}).status_code == 404
    assert post(c, "/api/auth/set-password", {"uid": uid, "token": token, "password": GOOD}).status_code == 200
    assert elsewhere.get("/api/auth/me").status_code == 401  # the account's other sessions end

    settings.PASSWORD_RESET_TIMEOUT = -1  # an expired link
    mail.outbox = []
    from django.core.cache import cache
    cache.clear()
    post(c, "/api/auth/password-link", {"email": "ana@example.com"})
    _, uid, token = link_in(mail.outbox[0])
    expired = c.get(f"/api/auth/password-link/{uid}/{token}")
    assert expired.status_code == 404 and "expired" in expired.json()["detail"]


def test_a_login_lasts_a_week_of_use_and_an_admin_12_hours(settings):
    student = User.objects.create_user("stu", password="pw")
    c = Client()
    assert post(c, "/api/auth/login", {"username": "stu", "password": "pw"}).status_code == 200
    session = SessionStore(c.cookies["sessionid"].value)
    assert abs(session.get_expiry_age() - 7 * 86400) < 60
    seen = session[SEEN]
    assert c.get("/api/auth/me").status_code == 200
    assert SessionStore(c.cookies["sessionid"].value)[SEEN] == seen  # not written again the same day

    session[SEEN] = int(time.time()) - 2 * 86400  # last pushed back two days ago
    session.save()
    c.get("/api/auth/me")
    assert SessionStore(c.cookies["sessionid"].value)[SEEN] >= seen  # used: rewritten, a week from now again

    User.objects.create_user("boss", password="pw", role="admin")
    a = Client()
    assert post(a, "/api/auth/login", {"username": "boss", "password": "pw"}).status_code == 200
    admin_session = SessionStore(a.cookies["sessionid"].value)
    assert 12 * 3600 - 60 < admin_session.get_expiry_age() <= 12 * 3600
    expiry = admin_session.get_expiry_date()
    a.get("/api/auth/me")
    assert SessionStore(a.cookies["sessionid"].value).get_expiry_date() == expiry  # fixed from the login
    assert student  # the student's session above is theirs
