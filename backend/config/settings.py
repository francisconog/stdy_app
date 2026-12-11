"""Django settings. Configuration comes from the environment / the repo's .env (see .env.example).

APP_ENV picks the environment, and most defaults follow from it (backend/docs/environments.md):
development (this machine), staging (a copy of production for trying things out) or production.
"""
from pathlib import Path

import environ
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent  # backend/
REPO_DIR = BASE_DIR.parent

env = environ.Env()
# DJANGO_ENV_FILE: another file, e.g. a .env.staging to try staging settings locally. No-op if it doesn't exist;
# variables already set in the environment win over the file.
environ.Env.read_env(env.str("DJANGO_ENV_FILE", default=str(REPO_DIR / ".env")))
NOTSET = environ.Env.NOTSET

# Unset means production: a forgotten setting fails closed (no debug pages, no default secret, HTTPS only)
ENVIRONMENTS = ("development", "staging", "production")
APP_ENV = env.str("APP_ENV", default="production")
if APP_ENV not in ENVIRONMENTS:
    raise ImproperlyConfigured(f"APP_ENV must be one of {', '.join(ENVIRONMENTS)}, not {APP_ENV!r}")
DEVELOPMENT, PRODUCTION = APP_ENV == "development", APP_ENV == "production"

DEBUG = env.bool("DJANGO_DEBUG", default=DEVELOPMENT)
if DEBUG and PRODUCTION:
    raise ImproperlyConfigured("DJANGO_DEBUG can't be on in production: error pages would show code and settings")
SECRET_KEY = env("DJANGO_SECRET_KEY", default="dev-only-insecure-key" if DEVELOPMENT else NOTSET)
if not DEVELOPMENT and len(SECRET_KEY) < 50:  # e.g. .env.example's "change-me"
    raise ImproperlyConfigured("DJANGO_SECRET_KEY is too short: generate one with "
                               "python -c \"import secrets; print(secrets.token_urlsafe(50))\"")
# Development defaults to this machine (".localhost" also lets brand hosts like amanda.localhost through); staging
# and production must name their domain(s), every brand's host included (brands.Brand.host)
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS",
                         default=["localhost", ".localhost", "127.0.0.1"] if DEVELOPMENT else NOTSET)
# Development only: this machine's address on the local network (Wi-Fi), to open the app from other devices.
# docker-compose.yml publishes the frontend on it too; empty: this machine only.
DEV_LAN_IP = env.str("DEV_LAN_IP", default="") if DEVELOPMENT else ""
if DEV_LAN_IP:
    ALLOWED_HOSTS.append(DEV_LAN_IP)

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "ninja",  # export_openapi_schema command, docs assets
    "accounts",
    "brands",
    "content",
    "study",
    "teaching",
    "materials",
    "audit",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",  # the language the app sends in Accept-Language
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "accounts.sessions.SessionLifetime",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# Postgres via DATABASE_URL (docker-compose.yml); SQLite when unset
DATABASES = {"default": env.db("DATABASE_URL", default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}")}
# Keep each worker's connection open between requests instead of reconnecting on every one (Postgres forks a
# backend process per connection); the health check drops a connection the server closed before reusing it.
DATABASES["default"]["CONN_MAX_AGE"] = env.int("DJANGO_CONN_MAX_AGE", default=60)
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Session-cookie auth for the SPA and the API, served from the same domain (SPA at /, API at /api).
# The SPA reads the CSRF cookie and sends it back in the X-CSRFToken header.
SESSION_COOKIE_HTTPONLY = True
# How long a login lasts (security #11, accounts/sessions.py): 7 days without using the app, the expiry pushed back
# at most once a day (not a write per request); an admin's session ends 12 hours after logging in, used or not.
SESSION_COOKIE_AGE = 60 * 60 * 24 * 7
SESSION_REFRESH_SECONDS = 60 * 60 * 24
ADMIN_SESSION_SECONDS = 60 * 60 * 12
# A set-password link (accounts/passwords.py) works for 3 days (Django's default, set here to be seen)
PASSWORD_RESET_TIMEOUT = 60 * 60 * 24 * 3
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = False  # the SPA must read it
CSRF_TRUSTED_ORIGINS = env.list("DJANGO_CSRF_TRUSTED_ORIGINS", default=[])
LOGIN_THROTTLE_RATE = env("DJANGO_LOGIN_THROTTLE_RATE", default="10/m")  # login attempts per IP (accounts/api.py)
# Proxies in front of Django that append the client's address to X-Forwarded-For: throttles (login attempts per
# IP) read the address the first of them saw, never a value the client wrote. 0 in development (Vite's proxy sends
# no X-Forwarded-For: the throttle uses REMOTE_ADDR); 2 elsewhere: Caddy at the edge, then the stack's nginx with
# proxy_add_x_forwarded_for (deploy/). Unset (Ninja's default) would key on the whole header, which a client can
# change on every request.
NINJA_NUM_PROXIES = env.int("DJANGO_NUM_PROXIES", default=0 if DEVELOPMENT else 2)

# HTTPS everywhere but development. The web server in front of Django terminates TLS and must set (overwrite,
# never pass on) X-Forwarded-Proto. Staging may turn it off to be tried over plain HTTP (e.g. on the local
# network); production can't.
HTTPS = env.bool("DJANGO_HTTPS", default=not DEVELOPMENT)
if PRODUCTION and not HTTPS:
    raise ImproperlyConfigured("DJANGO_HTTPS can't be off in production: logins would travel in the clear")
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = SECURE_SSL_REDIRECT = HTTPS
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https") if HTTPS else None
SECURE_REDIRECT_EXEMPT = [r"^api/health$"]  # the container's health check calls it over plain HTTP
# Browsers remember to use HTTPS only. Production starts at 30 days: raise it (and consider subdomains and
# preloading) once the domain is settled.
SECURE_HSTS_SECONDS = env.int("DJANGO_HSTS_SECONDS", default=60 * 60 * 24 * 30 if PRODUCTION else 0)

# Testing grants (an admin lets a test account see a deck whatever its license) exist outside production only.
# In production they can't be given and those that exist open nothing (content/models.py).
TESTING_GRANTS = not PRODUCTION

LANGUAGE_CODE = "en-us"  # without Accept-Language; the app sends the user's choice (frontend/src/lib/lang.tsx)
LANGUAGES = [("en", "English"), ("pt-br", "Português (Brasil)")]
LOCALE_PATHS = [BASE_DIR / "locale"]  # our messages; Django's own (password rules, admin) come with Django
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = Path(env("DJANGO_MEDIA_ROOT", default=str(BASE_DIR / "media")))
# Production: the web server serves MEDIA_ROOT under this internal-only prefix, and only when Django says so
# (X-Accel-Redirect, content/views.py). Empty: Django sends the file itself (development).
MEDIA_ACCEL_REDIRECT = env("DJANGO_MEDIA_ACCEL_REDIRECT", default="")

# E-mail: printed to the console in development; sent through an SMTP server elsewhere (Amazon SES, once a domain
# is verified there). Alerts use it (audit/alerts.py), and set-password links (accounts/passwords.py); sign-up will.
MAILERS = {"default": {"BACKEND": "django.core.mail.backends.console.EmailBackend"}} if DEVELOPMENT else {
    "default": {
        "BACKEND": "django.core.mail.backends.smtp.EmailBackend",
        "OPTIONS": {"host": env.str("DJANGO_EMAIL_HOST", default="localhost"),
                    "port": env.int("DJANGO_EMAIL_PORT", default=587),
                    "username": env.str("DJANGO_EMAIL_USER", default=""),
                    "password": env.str("DJANGO_EMAIL_PASSWORD", default=""),
                    "use_tls": True},
    },
}
# The sender (an address on a domain verified in SES) and who gets alerts (security #10, audit/alerts.py):
# comma-separated; empty, alerts only reach the app's log
DEFAULT_FROM_EMAIL = SERVER_EMAIL = env.str("DJANGO_EMAIL_FROM", default="") or "stdy@localhost"
ADMINS = env.list("DJANGO_ALERT_EMAILS", default=[])
EMAIL_SUBJECT_PREFIX = f"[stdy {APP_ENV}] "

# Logs go to stdout (docker compose logs app). Security events also go to the database (audit/), and server
# errors become alert e-mails (audit/errors.py) instead of Django's own, whose reports carry the request's
# headers, cookies and body.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"line": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"}},
    "filters": {"require_debug_false": {"()": "django.utils.log.RequireDebugFalse"}},
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "line"},
        "alert": {"class": "audit.errors.ErrorEmailHandler", "level": "ERROR", "filters": ["require_debug_false"]},
    },
    "loggers": {
        "django": {"handlers": ["console", "alert"], "level": "ERROR"},  # 500s and suspicious requests
        "stdy": {"handlers": ["console"], "level": "INFO"},  # stdy.audit (every event), stdy.alerts
    },
}

# Outputs of the ingest pipeline (python -m ingest) that `manage.py import_ingest` loads
# A deck's statistics need this many students first (teaching/stats.py): fewer would identify them. 1 outside
# production, so the page can be tried with one test account.
TEACHING_MIN_STUDENTS = env.int("DJANGO_TEACHING_MIN_STUDENTS", default=5 if PRODUCTION else 1)
INGEST_DATA_DIR = Path(env("INGEST_DATA_DIR", default=str(BASE_DIR / "data")))
