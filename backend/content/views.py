"""Media files (question figures, materials' images) behind the same access check as what shows them."""
import mimetypes

from django.conf import settings
from django.core.files.storage import default_storage
from django.http import FileResponse, Http404, HttpResponse

from content.models import Figure, Question

# a figure is shown as an image; if one is ever opened directly, nothing in it may run (SVG can carry scripts)
SANDBOX = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox"


def media(request, path: str):
    """Serve a figure only if the user may see a question that uses it, a material's image only if they may read
    the material; 404 otherwise (also when logged out), so a URL reveals nothing. Only paths stored on a Figure or a
    MaterialImage are served, so no other file is reachable. In
    production set MEDIA_ACCEL_REDIRECT (e.g. "/protected-media/") and let the web server send the file."""
    if path.startswith("materials/"):
        from materials.models import Material, MaterialImage  # materials depends on content

        allowed = MaterialImage.objects.filter(file=path,
                                               version__material__in=Material.objects.readable_by(request.user))
    else:
        allowed = Figure.objects.filter(file=path, question__in=Question.objects.visible_to(request.user))
    if not allowed.exists():
        raise Http404
    if settings.MEDIA_ACCEL_REDIRECT:
        response = HttpResponse(content_type=mimetypes.guess_type(path)[0] or "application/octet-stream")
        response["X-Accel-Redirect"] = settings.MEDIA_ACCEL_REDIRECT + path
    else:
        try:
            response = FileResponse(default_storage.open(path, "rb"))
        except FileNotFoundError:
            raise Http404 from None
    response["Cache-Control"] = "private, max-age=3600"
    response["Content-Security-Policy"] = SANDBOX
    return response
