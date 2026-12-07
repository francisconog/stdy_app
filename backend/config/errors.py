"""Error responses in the user's language: every API error is `{"detail": "<one readable sentence>"}`.

The app sends its language in Accept-Language (LocaleMiddleware activates it; translations in backend/locale).
Ninja's own 422 lists pydantic errors; here they become one message per field ("CEP: A CEP has 8 digits."),
and 429 (throttled) gets a translated message too.
"""
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from ninja import NinjaAPI
from ninja.errors import Throttled, ValidationError

FIELD_LABELS = {
    "full_name": gettext_lazy("Full name"),
    "preferred_name": gettext_lazy("Preferred name"),
    "birth_date": gettext_lazy("Birth date"),
    "phone": gettext_lazy("Phone"),
    "postal_code": gettext_lazy("CEP"),
    "street": gettext_lazy("Street"),
    "number": gettext_lazy("Number"),
    "complement": gettext_lazy("Complement"),
    "district": gettext_lazy("District"),
    "city": gettext_lazy("City"),
    "state": gettext_lazy("State"),
    "goals": gettext_lazy("Goals"),
    "daily_goal": gettext_lazy("Daily goal"),
    "level": gettext_lazy("Level"),
    "course": gettext_lazy("Course"),
    "institution": gettext_lazy("Institution"),
    "start_year": gettext_lazy("Start year"),
    "end_year": gettext_lazy("End year"),
    "status": gettext_lazy("Status"),
    "name": gettext_lazy("Exam"),
    "date": gettext_lazy("Date"),
    "email": gettext_lazy("E-mail"),
    "password": gettext_lazy("Password"),
    "current_password": gettext_lazy("Current password"),
    "new_password": gettext_lazy("New password"),
    "text": gettext_lazy("Text"),
    "rating": gettext_lazy("Rating"),
    "response": gettext_lazy("Answer"),
}


def _problem(error: dict) -> str:
    """What's wrong, without the field: our validators' own sentences, else a translated generic one."""
    ctx = error.get("ctx") or {}
    match error.get("type"):
        case "value_error":
            reason = ctx.get("error")
            return str(reason) if reason is not None else str(error.get("msg", "")).removeprefix("Value error, ")
        case "missing" | "string_too_short":
            return _("required.")
        case "string_too_long":
            return _("at most %(n)s characters.") % {"n": ctx.get("max_length")}
        case "greater_than_equal" | "greater_than":
            return _("at least %(n)s.") % {"n": ctx.get("ge", ctx.get("gt"))}
        case "less_than_equal" | "less_than":
            return _("at most %(n)s.") % {"n": ctx.get("le", ctx.get("lt"))}
        case "int_parsing" | "int_type" | "int_from_float":
            return _("not a whole number.")
        case "date_parsing" | "date_from_datetime_parsing" | "date_type" | "date_from_datetime_inexact":
            return _("not a valid date.")
        case "enum" | "literal_error":
            return _("not one of the options.")
    return str(error.get("msg", ""))


def readable(errors: list[dict]) -> str:
    """One sentence per problem; custom validators already name what they check, so they get no label."""
    out = []
    for error in errors:
        problem = _problem(error)
        field = next((str(part) for part in reversed(error.get("loc", ())) if isinstance(part, str)), "")
        label = FIELD_LABELS.get(field)
        if error.get("type") == "value_error" or label is None:
            out.append(problem[:1].upper() + problem[1:])
        else:
            out.append(f"{label}: {problem}")
    return " ".join(dict.fromkeys(out)) or _("Invalid data.")


def throttled_event(request) -> None:
    """A security event for a refused request (security #10), at most one a minute per address and path, so a
    flood of attempts doesn't become a flood of rows; a refused login also sends an alert (one an hour)."""
    from datetime import timedelta

    from django.utils import timezone

    from audit.alerts import alert
    from audit.events import client_ip, record
    from audit.models import Event, Kind

    ip = client_ip(request)
    recent = Event.objects.filter(kind=Kind.THROTTLED, ip=ip, detail__path=request.path,
                                  at__gte=timezone.now() - timedelta(minutes=1))
    if not recent.exists():
        record(Kind.THROTTLED, request, path=request.path)
    if request.path.endswith("/auth/login"):
        alert(f"throttled-login:{ip}", f"Too many login attempts from {ip}",
              f"Logins from {ip} are being refused for too many attempts (more than the login throttle allows)."
              f"\n\nSecurity events in the admin: /admin/audit/event/?ip={ip}")


def install(api: NinjaAPI) -> None:
    @api.exception_handler(ValidationError)
    def validation_error(request, exc: ValidationError):
        return api.create_response(request, {"detail": readable(exc.errors)}, status=422)

    @api.exception_handler(Throttled)
    def throttled(request, exc: Throttled):
        throttled_event(request)
        return api.create_response(request, {"detail": _("Too many attempts. Wait a minute and try again.")},
                                   status=429)
