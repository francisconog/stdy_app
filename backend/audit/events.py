"""Recording a security event (audit/models.py): `record(Kind.GRANT_GIVEN, request, deck=..., student=...)`.

Each event is a row, and a line in the app's log (logger `stdy.audit`). The detail holds what the event needs to
be understood later (ids, names, counts), never passwords, file contents or e-mail addresses.
"""
import ipaddress
import json
import logging

from django.conf import settings

from audit.models import Event

log = logging.getLogger("stdy.audit")


def client_ip(request) -> str | None:
    """The client's address, as the login throttle reads it (Ninja's rule, NINJA_NUM_PROXIES): the address the
    first trusted proxy saw, never a value the client wrote. None when it isn't an address."""
    addr = request.META.get("REMOTE_ADDR")
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    proxies = settings.NINJA_NUM_PROXIES
    if proxies and xff:
        parts = xff.split(",")
        addr = parts[-min(proxies, len(parts))].strip()
    try:
        return str(ipaddress.ip_address(addr))
    except ValueError:
        return None


def record(kind: str, request=None, *, user=None, username: str = "", **detail) -> Event:
    """Records who (`user`, else the request's logged-in user; `username` for a failed login), from where (the
    request's client address) and what (`detail`)."""
    if user is None and request is not None and getattr(request, "user", None) is not None \
            and request.user.is_authenticated:
        user = request.user
    event = Event.objects.create(kind=kind, user_id=user.pk if user else None,
                                 username=(username or (user.username if user else ""))[:150],
                                 ip=client_ip(request) if request is not None else None, detail=detail)
    log.info("%s user=%s ip=%s %s", kind, event.username or "-", event.ip or "-",
             json.dumps(detail, default=str, ensure_ascii=False))
    return event
