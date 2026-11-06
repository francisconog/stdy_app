"""Auth endpoints (/api/auth/...): session-cookie login for the SPA, served from the same domain."""
from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.middleware.csrf import get_token
from django.utils.translation import gettext as _
from ninja import Field as SchemaField
from ninja import Router, Schema, Status
from ninja.throttling import AnonRateThrottle
from ninja.utils import check_csrf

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
