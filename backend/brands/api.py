"""The brand of the host the app was opened on: public, since the login page wears it too. It says nothing about
users or content: a name, a logo and colors."""
import mimetypes

from django.conf import settings
from django.core.files.storage import default_storage
from django.http import FileResponse, Http404, HttpResponse
from ninja import Field, Router, Schema

from brands import hosts

router = Router(tags=["brand"])
PLATFORM_NAME = "stdy"  # until the product is named (ROADMAP, "Product name")


class BrandOut(Schema):
    name: str = Field(description="Shown in the top bar, the page title and the login page")
    logo_url: str | None = Field(description="The logo (on the login page); null without one")
    palette: dict[str, str] = Field(description="CSS custom properties to set on <html>; empty: the platform's "
                                                "own look (styles.css)")


@router.get("/brand", response=BrandOut, auth=None)
def brand(request):
    b = hosts.current(request)
    if b is None:
        return {"name": PLATFORM_NAME, "logo_url": None, "palette": {}}
    logo = f"/api/brand/logo?v={int(b.updated_at.timestamp())}" if b.logo else None
    return {"name": b.name, "logo_url": logo, "palette": b.palette()}


@router.get("/brand/logo", auth=None, include_in_schema=False)
def logo(request):
    """The host's brand logo (an image file, checked on upload). The URL changes with the logo, so it is cached."""
    b = hosts.current(request)
    if b is None or not b.logo:
        raise Http404
    if settings.MEDIA_ACCEL_REDIRECT:
        response = HttpResponse(content_type=mimetypes.guess_type(b.logo.name)[0] or "application/octet-stream")
        response["X-Accel-Redirect"] = settings.MEDIA_ACCEL_REDIRECT + b.logo.name
    else:
        try:
            response = FileResponse(default_storage.open(b.logo.name, "rb"))
        except FileNotFoundError:
            raise Http404 from None
    response["Cache-Control"] = "public, max-age=86400"
    response["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return response
