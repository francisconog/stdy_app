"""The brand of the host the app was opened on: public, since the login page wears it too. It says nothing about
users or content: a name, logos and colors."""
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
    logo_url: str | None = Field(description="The logo, for light backgrounds; null without one")
    logo_dark_url: str | None = Field(description="The logo for dark backgrounds; null without one (the logo is "
                                                  "then drawn as a light silhouette there). The top bar is "
                                                  "always dark: a light one fails the palette's checks")
    palette: dict[str, str] = Field(description="CSS custom properties to set on <html>; empty: the platform's "
                                                "own look (styles.css)")


@router.get("/brand", response=BrandOut, auth=None)
def brand(request):
    b = hosts.current(request)
    if b is None:
        return {"name": PLATFORM_NAME, "logo_url": None, "logo_dark_url": None, "palette": {}}
    version = int(b.updated_at.timestamp())
    return {
        "name": b.name,
        "logo_url": f"/api/brand/logo?v={version}" if b.logo else None,
        "logo_dark_url": f"/api/brand/logo-dark?v={version}" if b.logo and b.logo_dark else None,
        "palette": b.palette(),
    }


def image_response(file) -> HttpResponse:
    """A brand image (checked on upload). Its URL changes with the brand, so it is cached."""
    if not file:
        raise Http404
    if settings.MEDIA_ACCEL_REDIRECT:
        response = HttpResponse(content_type=mimetypes.guess_type(file.name)[0] or "application/octet-stream")
        response["X-Accel-Redirect"] = settings.MEDIA_ACCEL_REDIRECT + file.name
    else:
        try:
            response = FileResponse(default_storage.open(file.name, "rb"))
        except FileNotFoundError:
            raise Http404 from None
    response["Cache-Control"] = "public, max-age=86400"
    response["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return response


@router.get("/brand/logo", auth=None, include_in_schema=False)
def logo(request):
    """The host's brand logo."""
    b = hosts.current(request)
    return image_response(b.logo if b else None)


@router.get("/brand/logo-dark", auth=None, include_in_schema=False)
def logo_dark(request):
    """The host's brand logo for dark backgrounds."""
    b = hosts.current(request)
    return image_response(b.logo_dark if b and b.logo else None)
