"""The JSON API, mounted at /api. OpenAPI schema at /api/openapi.json (input for openapi-typescript in the
frontend), interactive docs at /api/docs; both for admins only (they list every endpoint).

Every endpoint requires a logged-in session (`django_auth`) unless it says `auth=None`. Session auth also
enforces CSRF on unsafe methods: the SPA sends the `csrftoken` cookie back in the X-CSRFToken header.
Routers live next to their app: accounts/api.py (auth), accounts/me.py (the user's own account), brands/api.py
(the host's brand: public), content/api.py,
study/api.py (study/stats.py: the home page),
teaching/api.py (the teacher's decks, students and statistics), materials/api.py (reading materials, and
uploading them in the teacher's area). Errors are one readable sentence in the user's language
(config/errors.py).
"""
from typing import Literal

from django.conf import settings
from django.contrib.auth.decorators import user_passes_test
from ninja import Field, NinjaAPI, Schema
from ninja.security import django_auth

from accounts.api import router as auth_router
from accounts.me import router as me_router
from brands.api import router as brand_router
from config import errors
from content.api import router as content_router
from materials.api import router as materials_router
from study.api import router as study_router
from teaching.api import router as teaching_router

admins_only = user_passes_test(lambda u: u.is_active and u.is_superuser, login_url="/admin/login/")
api = NinjaAPI(title="stdy API", version="0.2.0", auth=django_auth, docs_decorator=admins_only)
errors.install(api)
api.add_router("/auth", auth_router)
api.add_router("/me", me_router)
api.add_router("/", brand_router)
api.add_router("/", content_router)
api.add_router("/", study_router)
api.add_router("/", teaching_router)
api.add_router("/", materials_router)


class Health(Schema):
    status: str
    environment: Literal["development", "staging", "production"] = Field(
        description="APP_ENV: the app marks development and staging, so they aren't mistaken for production")


@api.get("/health", response=Health, auth=None, tags=["meta"])
def health(request):
    return {"status": "ok", "environment": settings.APP_ENV}
