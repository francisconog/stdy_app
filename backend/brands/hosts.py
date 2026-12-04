"""The brand of a request, from the host name it was sent to.

A host that is no brand's (localhost, the platform's own domain) shows the platform: its default look and every
deck the user can see. Which hosts reach the app at all is ALLOWED_HOSTS' job.
"""
from brands.models import Brand

_UNSET = object()


def host_of(request) -> str:
    host = request.get_host().lower()
    return host if host.endswith("]") else host.rsplit(":", 1)[0]  # drop the port ([::1] has colons of its own)


def current(request) -> Brand | None:
    """The request's brand, looked up once per request (only the endpoints that need it pay the query)."""
    brand = getattr(request, "_brand", _UNSET)
    if brand is _UNSET:
        brand = request._brand = Brand.objects.filter(host=host_of(request)).first()
    return brand


def brand_id(request) -> int | None:
    """The request's brand id, for `Question.objects.in_brand` (None: the platform's own host)."""
    brand = current(request)
    return brand.pk if brand else None
