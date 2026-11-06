"""The API's messages in the user's language: the app sends Accept-Language, LocaleMiddleware activates it, and
errors (ours, Django's password rules, pydantic's validation) come back as one readable sentence in it."""
import json
import re
from pathlib import Path

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client
from django.utils import translation

pytestmark = pytest.mark.django_db
PT = {"HTTP_ACCEPT_LANGUAGE": "pt-BR"}
PO = Path(settings.BASE_DIR) / "locale" / "pt_BR" / "LC_MESSAGES" / "django.po"


@pytest.fixture
def ana():
    user = get_user_model().objects.create_user("ana", password="old-Pass-123")
    client = Client()
    client.force_login(user)
    return client


def put(client, path, body, **headers):
    return client.put(path, json.dumps(body), content_type="application/json", **headers)


def test_login_error_follows_accept_language():
    get_user_model().objects.create_user("u", password="right-Pass-123")
    body = json.dumps({"username": "u", "password": "wrong"})
    en = Client().post("/api/auth/login", body, content_type="application/json")
    pt = Client().post("/api/auth/login", body, content_type="application/json", **PT)
    assert en.json() == {"detail": "Invalid username or password."}
    assert pt.json() == {"detail": "Usuário ou senha inválidos."}


def test_validation_errors_are_one_readable_sentence(ana):
    assert put(ana, "/api/me/profile", {"postal_code": "123"}).json() == {"detail": "A CEP has 8 digits."}
    assert put(ana, "/api/me/profile", {"postal_code": "123"}, **PT).json() == {"detail": "Um CEP tem 8 dígitos."}
    too_long = put(ana, "/api/me/profile", {"full_name": "x" * 151, "daily_goal": 0}, **PT).json()["detail"]
    assert too_long == "Nome completo: no máximo 150 caracteres. Meta diária: no mínimo 1."
    assert put(ana, "/api/me/profile", {"birth_date": "soon"}).json() == {"detail": "Birth date: not a valid date."}
    level = put(ana, "/api/me/education", [{"level": "wizard"}], **PT).json()["detail"]
    assert level == "Nível: não é uma das opções."


def test_django_password_rules_come_translated(ana):
    r = ana.post("/api/me/password", json.dumps({"current_password": "old-Pass-123", "new_password": "abc"}),
                 content_type="application/json", **PT)
    assert r.status_code == 422 and "senha" in r.json()["detail"].lower()


def po_entries() -> dict[str, str]:
    text = PO.read_text(encoding="utf-8")
    entries = {}
    for block in text.split("\n\n"):
        m = re.search(r'^msgid ((?:".*"\n)+)msgstr ((?:".*"\n?)+)', block, re.M)
        if m:
            msgid, msgstr = ("".join(re.findall(r'"(.*)"', g)) for g in m.groups())
            if msgid:
                entries[msgid.replace('\\"', '"')] = msgstr.replace('\\"', '"')
    return entries


def test_every_message_is_translated_and_compiled():
    """Every msgid has a Portuguese msgstr, and the compiled .mo says the same (run compilemessages)."""
    entries = po_entries()
    assert len(entries) > 40
    assert [k for k, v in entries.items() if not v] == []
    with translation.override("pt-br"):
        stale = [k for k, v in entries.items() if translation.gettext(k) != v]
    assert stale == [], "django.mo is out of date: python manage.py compilemessages"
