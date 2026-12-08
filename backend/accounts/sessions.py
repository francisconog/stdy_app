"""How long a login lasts (security #11; the numbers are settings): a student's or a teacher's session ends after
SESSION_COOKIE_AGE (7 days) without using the app, an admin's ADMIN_SESSION_SECONDS (12 hours) after logging in,
used or not, since an admin can change anything. Changing the password in the app already ends the user's other
sessions (accounts/me.py).

Django pushes a session's expiry back only when the session is saved, so `keep` marks it changed at most once per
SESSION_REFRESH_SECONDS (a day): the expiry moves with use without a write on every request.
"""
import time
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver
from django.utils import timezone

SEEN = "_seen_at"  # when the session last pushed its expiry back (seconds since the epoch)
EXPIRY = "_session_expiry"  # Django's key for a session's own expiry (set_expiry)


def keep(session, user) -> None:
    if user.is_superuser:
        if EXPIRY not in session:  # fixed from the login, or from becoming an admin
            session.set_expiry(timezone.now() + timedelta(seconds=settings.ADMIN_SESSION_SECONDS))
        return
    now = int(time.time())
    if now - session.get(SEEN, 0) >= settings.SESSION_REFRESH_SECONDS:
        session[SEEN] = now  # saved by SessionMiddleware, with a new expiry SESSION_COOKIE_AGE from now


class SessionLifetime:
    """After AuthenticationMiddleware: keeps a logged-in user's session to its lifetime."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            keep(request.session, request.user)
        return self.get_response(request)


@receiver(user_logged_in)
def started(sender, request, user, **kwargs):
    """The login sets the lifetime (the request's middleware ran before it, when nobody was logged in)."""
    if request is not None and hasattr(request, "session"):
        keep(request.session, user)
