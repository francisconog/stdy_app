from django.conf import settings
from django.contrib import admin
from django.urls import path

from config.api import api
from content.views import media

# the admin's title says which environment it is, except in production
admin.site.site_header = admin.site.site_title = "stdy" + ("" if settings.PRODUCTION else f" · {settings.APP_ENV}")

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", api.urls),
    # media is never served as plain files: each request is checked like the question it belongs to
    path(f"{settings.MEDIA_URL.lstrip('/')}<path:path>", media, name="media"),
]
