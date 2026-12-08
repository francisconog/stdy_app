"""The brand of the host the app was opened on: public, since the login page wears it too. It says nothing about
users or content: a name, logos, an icon and colors. The icon and the manifest are linked from index.html, so
the browser tab and an app installed from the home screen wear the host's brand."""
import mimetypes

from django.conf import settings
from django.core.files.storage import default_storage
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from ninja import Field, Router, Schema

from brands import colors, hosts, icons

router = Router(tags=["brand"])
PLATFORM_NAME = "stdy"  # until the product is named (ROADMAP, "Product name")
PLATFORM_TOPBAR, PLATFORM_TOPBAR_TEXT, PLATFORM_BACKGROUND = "#4c1c24", "#f1f1f1", "#f1f1f1"  # as in styles.css


class BrandOut(Schema):
    name: str = Field(description="Shown in the top bar, the page title and the login page")
    logo_url: str | None = Field(description="The logo, for light backgrounds; null without one")
    logo_dark_url: str | None = Field(description="The logo for dark backgrounds; null without one (the logo is "
                                                  "then drawn as a light silhouette there). The top bar is "
                                                  "always dark: a light one fails the palette's checks")
    palette: dict[str, str] = Field(description="CSS custom properties to set on <html>; empty: the platform's "
                                                "own look (styles.css)")
    icon_url: str = Field(description="The browser tab's and the home screen's icon: the one uploaded, or the "
                                      "brand's initial on its top bar's color")


@router.get("/brand", response=BrandOut, auth=None)
def brand(request):
    b = hosts.current(request)
    if b is None:
        return {"name": PLATFORM_NAME, "logo_url": None, "logo_dark_url": None, "palette": {}, "icon_url": icon_url(b)}
    version = int(b.updated_at.timestamp())
    return {
        "name": b.name,
        "logo_url": f"/api/brand/logo?v={version}" if b.logo else None,
        "logo_dark_url": f"/api/brand/logo-dark?v={version}" if b.logo and b.logo_dark else None,
        "palette": b.palette(),
        "icon_url": icon_url(b),
    }


def icon_url(b) -> str:
    return f"/api/brand/icon?v={int(b.updated_at.timestamp())}" if b else "/api/brand/icon"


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


def icon_response(b) -> HttpResponse:
    """A brand's icon: the one uploaded, or its initial drawn on its top bar's color (the platform's without a
    brand)."""
    if b and b.icon:
        return image_response(b.icon)
    if b:
        name, background, text = b.name, b.topbar, colors.text_on(b.topbar)
    else:
        name, background, text = PLATFORM_NAME, PLATFORM_TOPBAR, PLATFORM_TOPBAR_TEXT
    response = HttpResponse(icons.letter_icon(icons.initial(name), background, text), content_type="image/png")
    response["Cache-Control"] = "public, max-age=86400"
    response["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return response


@router.get("/brand/icon", auth=None, include_in_schema=False)
def icon(request):
    """The host's icon (index.html links it for the tab and the iPhone's home screen)."""
    return icon_response(hosts.current(request))


@router.get("/brand/manifest", auth=None, include_in_schema=False)
def manifest(request):
    """The web app manifest of the host: "Add to Home Screen" installs the brand's app, with its name, icon and
    colors, opening without the browser's bar. No service worker yet: offline is still the answers' outbox."""
    b = hosts.current(request)
    src = icon_url(b)
    if b and b.icon:
        kind = mimetypes.guess_type(b.icon.name)[0] or "image/png"
        icons_out = [{"src": src, "sizes": f"{b.icon.width}x{b.icon.height}", "type": kind, "purpose": "any"}]
    else:  # drawn full-bleed, so phones may crop it to their shape
        size = f"{icons.SIZE}x{icons.SIZE}"
        icons_out = [{"src": src, "sizes": size, "type": "image/png", "purpose": purpose}
                     for purpose in ("any", "maskable")]
    name = b.name if b else PLATFORM_NAME
    response = JsonResponse({
        "id": "/", "name": name, "short_name": name, "start_url": "/", "scope": "/", "display": "standalone",
        "background_color": PLATFORM_BACKGROUND, "theme_color": b.topbar if b else PLATFORM_TOPBAR,
        "icons": icons_out,
    }, content_type="application/manifest+json")
    response["Cache-Control"] = "public, max-age=3600"
    return response
