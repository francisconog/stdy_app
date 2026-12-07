"""APP_ENV: what follows from each environment (backend/docs/environments.md). Settings are checked in a fresh
interpreter per case, with no .env file, so only the variables given here count."""
import json
import os
import subprocess
import sys
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import CommandError, call_command

from content.models import AccessGrant
from tests.test_access import client_for, visible, world  # noqa: F401 (world is a fixture)

BACKEND = Path(__file__).resolve().parent.parent
KEY = "k" * 50
PRINTED = ["APP_ENV", "DEBUG", "ALLOWED_HOSTS", "SESSION_COOKIE_SECURE", "SECURE_SSL_REDIRECT",
           "SECURE_HSTS_SECONDS", "TESTING_GRANTS", "TEACHING_MIN_STUDENTS", "NINJA_NUM_PROXIES"]


def load_settings(**variables) -> dict:
    """The settings an environment with only these variables gets, or the configuration error's message."""
    code = ("import json, config.settings as s; "
            f"print(json.dumps({{k: getattr(s, k) for k in {PRINTED!r}}}))")
    env = {"PATH": os.environ["PATH"], "DJANGO_ENV_FILE": os.devnull, **variables}
    done = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env=env, capture_output=True, text=True)
    if done.returncode:
        return {"error": done.stderr.strip().splitlines()[-1]}
    return json.loads(done.stdout)


def test_development_is_open_to_this_machine_and_the_lan_ip():
    s = load_settings(APP_ENV="development", DEV_LAN_IP="192.168.0.10")
    assert s == {"APP_ENV": "development", "DEBUG": True,
                 "ALLOWED_HOSTS": ["localhost", ".localhost", "127.0.0.1", "192.168.0.10"],  # .localhost: brand hosts
                 "SESSION_COOKIE_SECURE": False, "SECURE_SSL_REDIRECT": False, "SECURE_HSTS_SECONDS": 0,
                 "TESTING_GRANTS": True, "TEACHING_MIN_STUDENTS": 1, "NINJA_NUM_PROXIES": 0}


def test_production_is_the_default_and_strict():
    s = load_settings(DJANGO_SECRET_KEY=KEY, DJANGO_ALLOWED_HOSTS="stdy.example.com",
                      DEV_LAN_IP="192.168.0.10")  # ignored outside development
    assert s == {"APP_ENV": "production", "DEBUG": False, "ALLOWED_HOSTS": ["stdy.example.com"],
                 "SESSION_COOKIE_SECURE": True, "SECURE_SSL_REDIRECT": True, "SECURE_HSTS_SECONDS": 2592000,
                 "TESTING_GRANTS": False, "TEACHING_MIN_STUDENTS": 5,
                 "NINJA_NUM_PROXIES": 2}  # Caddy, then the stack's nginx (deploy/): the throttle keys on the client


def test_staging_is_production_with_test_accounts():
    s = load_settings(APP_ENV="staging", DJANGO_SECRET_KEY=KEY, DJANGO_ALLOWED_HOSTS="staging.example.com",
                      DJANGO_HTTPS="false")  # e.g. tried over plain HTTP on the local network
    assert (s["DEBUG"], s["SESSION_COOKIE_SECURE"], s["SECURE_HSTS_SECONDS"]) == (False, False, 0)
    assert (s["TESTING_GRANTS"], s["TEACHING_MIN_STUDENTS"], s["NINJA_NUM_PROXIES"]) == (True, 1, 2)


HOSTS = {"DJANGO_ALLOWED_HOSTS": "stdy.example.com"}


@pytest.mark.parametrize("variables, message", [
    ({"APP_ENV": "prod"}, "APP_ENV must be one of development, staging, production, not 'prod'"),
    (HOSTS, "Set the DJANGO_SECRET_KEY environment variable"),
    ({"DJANGO_SECRET_KEY": "change-me", **HOSTS}, "DJANGO_SECRET_KEY is too short"),
    ({"DJANGO_SECRET_KEY": KEY}, "Set the DJANGO_ALLOWED_HOSTS environment variable"),
    ({"DJANGO_SECRET_KEY": KEY, **HOSTS, "DJANGO_DEBUG": "true"}, "DJANGO_DEBUG can't be on in production"),
    ({"DJANGO_SECRET_KEY": KEY, **HOSTS, "DJANGO_HTTPS": "false"}, "DJANGO_HTTPS can't be off in production"),
    ({"APP_ENV": "staging", **HOSTS}, "Set the DJANGO_SECRET_KEY environment variable"),
])
def test_unsafe_settings_are_refused(variables, message):
    assert message in load_settings(**variables).get("error", "")


@pytest.mark.django_db
def test_production_has_no_testing_access(world, settings):
    users, decks, _ = world
    stu = users["stu"]
    AccessGrant.objects.create(user=stu, edition=decks["gre"], source=AccessGrant.Source.TESTING)
    assert visible(stu) == {"gr0568"}

    settings.TESTING_GRANTS = False  # production
    assert visible(stu) == set()  # an existing testing grant opens nothing
    with pytest.raises(PermissionError):
        AccessGrant.objects.create(user=stu, edition=decks["ana"], source=AccessGrant.Source.TESTING)
    with pytest.raises(CommandError, match="doesn't exist in production"):
        call_command("grant_access", "--user", "stu", "--testing", stdout=StringIO())
    form = client_for(users["admin"]).get("/admin/content/accessgrant/add/").content.decode()
    assert 'value="manual"' in form and 'value="testing"' not in form
