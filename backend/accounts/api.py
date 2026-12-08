"""Auth endpoints (/api/auth/...): session-cookie login for the SPA, served from the same domain, and setting a
password through an e-mailed link (accounts/passwords.py)."""
from django.conf import settings
from django.contrib.auth import authenticate, login, logout, password_validation
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.middleware.csrf import get_token
from django.utils.translation import gettext as _
from ninja import Field as SchemaField
from ninja import Router, Schema, Status
from ninja.throttling import AnonRateThrottle
from ninja.utils import check_csrf

from accounts import passwords
from accounts.models import User
from audit.events import record
from audit.models import Kind

router = Router(tags=["auth"])


class Error(Schema):
    detail: str


class LoginIn(Schema):
    username: str
    password: str


class Me(Schema):
    id: int
    username: str
    email: str
    role: str = SchemaField(description="admin | owner | student")
    display_name: str = SchemaField(description="Preferred name, else first name, else username")


class LoginThrottle(AnonRateThrottle):
    """Login attempts per IP address (brute force); the rate is the LOGIN_THROTTLE_RATE setting."""

    def __init__(self):
        super().__init__(settings.LOGIN_THROTTLE_RATE)


@router.get("/csrf", auth=None)
def csrf(request):
    """Sets the `csrftoken` cookie (get_token makes the CSRF middleware send it). The SPA calls it once, then
    sends the cookie value in X-CSRFToken."""
    return {"csrftoken": get_token(request)}


@router.post("/login", response={200: Me, 400: Error, 403: Error}, auth=None, throttle=[LoginThrottle()])
def login_view(request, data: LoginIn):
    # Ninja only checks CSRF on cookie-authenticated endpoints; login has no session yet, so check it here
    # (prevents login CSRF: a third-party site logging the browser into another account)
    if check_csrf(request) is not None:
        return Status(403, {"detail": "CSRF check failed: call /api/auth/csrf and send X-CSRFToken"})
    user = authenticate(request, username=data.username, password=data.password)
    if user is None:
        return Status(400, {"detail": _("Invalid username or password.")})
    login(request, user)  # rotates the session and CSRF token; the new csrftoken cookie comes with this response
    return Status(200, user)


@router.post("/logout", response={204: None})
def logout_view(request):
    logout(request)
    return Status(204, None)


@router.get("/me", response=Me)
def me(request):
    return request.user


# --- setting a password through a link ------------------------------------------------------------------
LINK_EVERY_SECONDS = 60  # one link a minute per account at most: nobody can flood an inbox from many addresses


class PasswordLinkIn(Schema):
    email: str


class LinkOut(Schema):
    username: str = SchemaField(description="The account the link sets the password of")


class SetPasswordIn(Schema):
    uid: str
    token: str
    password: str


def _csrf_failed(request):
    # no session yet: Ninja doesn't check CSRF on these, as for login
    if check_csrf(request) is not None:
        return Status(403, {"detail": "CSRF check failed: call /api/auth/csrf and send X-CSRFToken"})
    return None


@router.post("/password-link", response={204: None, 403: Error}, auth=None, throttle=[LoginThrottle()])
def password_link(request, data: PasswordLinkIn):
    """A forgotten password: e-mails a link to the active account using this address, if there is one. The answer
    is the same either way, so it doesn't tell which addresses have accounts."""
    if failed := _csrf_failed(request):
        return failed
    user = User.objects.filter(email__iexact=data.email.strip(), is_active=True).exclude(email="").first()
    if user and cache.add(f"password-link:{user.pk}", True, LINK_EVERY_SECONDS):
        passwords.send(request, user, invitation=False)
    return Status(204, None)


@router.get("/password-link/{uid}/{token}", response={200: LinkOut, 404: Error}, auth=None,
            throttle=[LoginThrottle()])
def check_link(request, uid: str, token: str):
    """Whether a link still works (the page says so before a password is typed)."""
    user = passwords.user_for(uid, token)
    if user is None:
        return Status(404, {"detail": _("This link has expired or was already used: ask for a new one.")})
    return Status(200, {"username": user.username})


@router.post("/set-password", response={200: Me, 400: Error, 403: Error, 404: Error}, auth=None,
             throttle=[LoginThrottle()])
def set_password(request, data: SetPasswordIn):
    """Sets the password a link is for, and logs the account in (the link then stops working: the password and the
    last login are part of its token). The account's other sessions end."""
    if failed := _csrf_failed(request):
        return failed
    user = passwords.user_for(data.uid, data.token)
    if user is None:
        return Status(404, {"detail": _("This link has expired or was already used: ask for a new one.")})
    try:
        password_validation.validate_password(data.password, user)
    except ValidationError as e:
        return Status(400, {"detail": " ".join(e.messages)})
    user.set_password(data.password)
    user.save(update_fields=["password"])
    record(Kind.PASSWORD_CHANGED, request, user=user, via="link")
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    return Status(200, user)
