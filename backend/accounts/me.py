"""The logged-in user's own account (/api/me/...): profile, education, target exams, e-mail, password.

Every endpoint reads or writes `request.user`'s rows only and takes no ids: there is no other user's row to
reach (no IDOR by construction). Lists (education, target exams) are replaced as a whole, so they need no ids
either. Changing the e-mail or the password asks for the current password (a stolen session alone can't take
the account over), throttled per user.
"""
import datetime as dt
import re
import zoneinfo

from django.conf import settings
from django.contrib.auth import password_validation, update_session_auth_hash
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models.functions import Lower
from django.utils.translation import gettext as _
from ninja import Field as SchemaField
from ninja import Router, Schema, Status
from ninja.throttling import UserRateThrottle
from pydantic import field_validator

from accounts.models import BR_STATES, Education, Profile, TargetExam, User
from audit.events import record
from audit.models import Kind
from content.models import Exam, Question

router = Router(tags=["me"])

MAX_ITEMS = 20  # education entries / target exams per user
TIME_ZONES = zoneinfo.available_timezones()


class Error(Schema):
    detail: str


class PasswordCheckThrottle(UserRateThrottle):
    """Endpoints that check the current password: per user, at the login rate (guessing it from a session)."""
    scope = "password_check"

    def __init__(self):
        super().__init__(settings.LOGIN_THROTTLE_RATE)


def profile_of(user: User) -> Profile:
    return Profile.objects.get_or_create(user=user)[0]


def _digits(value: str) -> str:
    return re.sub(r"\D", "", value or "")


# --- schemas -----------------------------------------------------------------------------------------
class EducationIO(Schema):
    level: Education.Level
    course: str = SchemaField("", max_length=150)
    institution: str = SchemaField("", max_length=150)
    start_year: int | None = SchemaField(None, ge=1940, le=2100)
    end_year: int | None = SchemaField(None, ge=1940, le=2100)
    status: Education.Status = Education.Status.COMPLETED

    @field_validator("course", "institution")
    @classmethod
    def strip(cls, value: str) -> str:
        return value.strip()

    @field_validator("end_year")
    @classmethod
    def ends_after_start(cls, value, info):
        start = info.data.get("start_year")
        if value is not None and start is not None and value < start:
            raise ValueError(_("The end year comes before the start year."))
        return value


class TargetExamIn(Schema):
    name: str = SchemaField(min_length=1, max_length=150)
    date: dt.date | None = None

    @field_validator("name")
    @classmethod
    def strip(cls, value: str) -> str:
        if not value.strip():
            raise ValueError(_("The exam needs a name."))
        return value.strip()


class TargetExamOut(Schema):
    name: str
    date: dt.date | None
    exam: str | None = SchemaField(description="Slug of the app's exam with this name, if the user can see it")


class ProfileIn(Schema):
    """Everything optional except where noted; empty strings clear a field."""
    full_name: str = SchemaField("", max_length=150)
    preferred_name: str = SchemaField("", max_length=60)
    birth_date: dt.date | None = None
    phone: str = SchemaField("", max_length=30, description="Any format; stored as digits (DDD + number)")
    postal_code: str = SchemaField("", max_length=12, description="CEP, any format; stored as 8 digits")
    street: str = SchemaField("", max_length=150)
    number: str = SchemaField("", max_length=20)
    complement: str = SchemaField("", max_length=100)
    district: str = SchemaField("", max_length=100)
    city: str = SchemaField("", max_length=100)
    state: str = SchemaField("", max_length=2, description="UF, e.g. CE")
    goals: str = SchemaField("", max_length=2000)
    daily_goal: int | None = SchemaField(None, ge=1, le=1000, description="Answers per day")

    @field_validator("full_name", "preferred_name", "street", "number", "complement", "district", "city", "goals")
    @classmethod
    def strip(cls, value: str) -> str:
        return value.strip()

    @field_validator("birth_date")
    @classmethod
    def plausible_birth_date(cls, value):
        if value is not None and not (dt.date(1900, 1, 1) <= value <= dt.date.today()):
            raise ValueError(_("Not a plausible birth date."))
        return value

    @field_validator("phone")
    @classmethod
    def phone_digits(cls, value: str) -> str:
        digits = _digits(value)
        if digits and not 10 <= len(digits) <= 13:  # DDD + 8/9 digits, optionally with the country code 55
            raise ValueError(_("A phone number has 10 or 11 digits with the area code (DDD)."))
        return digits

    @field_validator("postal_code")
    @classmethod
    def cep_digits(cls, value: str) -> str:
        digits = _digits(value)
        if digits and len(digits) != 8:
            raise ValueError(_("A CEP has 8 digits."))
        return digits

    @field_validator("state")
    @classmethod
    def known_state(cls, value: str) -> str:
        value = value.strip().upper()
        if value and value not in BR_STATES:
            raise ValueError(_("Not a Brazilian state (UF)."))
        return value


class ProfileOut(ProfileIn):
    username: str
    email: str
    role: str
    date_joined: dt.date
    display_name: str
    time_zone: str
    education: list[EducationIO]
    target_exams: list[TargetExamOut]


class TimeZoneIn(Schema):
    time_zone: str = SchemaField(max_length=64, description="IANA name from the browser, e.g. America/Fortaleza")

    @field_validator("time_zone")
    @classmethod
    def known(cls, value: str) -> str:
        if value not in TIME_ZONES:
            raise ValueError(_("Unknown time zone."))
        return value


class EmailIn(Schema):
    email: str = SchemaField(max_length=254)
    password: str = SchemaField(description="The current password")


class PasswordIn(Schema):
    current_password: str
    new_password: str = SchemaField(max_length=128)


PROFILE_FIELDS = list(ProfileIn.model_fields)


def _out(user: User) -> dict:
    profile = profile_of(user)
    return {**{f: getattr(profile, f) for f in PROFILE_FIELDS}, "username": user.username, "email": user.email,
            "role": user.role, "date_joined": user.date_joined.date(), "display_name": user.display_name,
            "time_zone": profile.time_zone,
            "education": list(user.education.values("level", "course", "institution", "start_year", "end_year",
                                                    "status")),
            "target_exams": [{"name": t.name, "date": t.date, "exam": t.exam_id} for t in user.target_exams.all()]}


# --- endpoints -----------------------------------------------------------------------------------------
@router.get("/profile", response=ProfileOut)
def get_profile(request):
    return _out(request.user)


@router.put("/profile", response=ProfileOut)
def save_profile(request, data: ProfileIn):
    profile = profile_of(request.user)
    for name, value in data.dict().items():
        setattr(profile, name, value)
    profile.save()
    return _out(request.user)


@router.put("/education", response={200: ProfileOut, 422: Error})
def save_education(request, data: list[EducationIO]):
    """Replaces the user's education list (in this order)."""
    if len(data) > MAX_ITEMS:
        return Status(422, {"detail": _("At most %(n)d entries.") % {"n": MAX_ITEMS}})
    with transaction.atomic():
        request.user.education.all().delete()
        Education.objects.bulk_create([Education(user=request.user, position=i, **e.dict()) for i, e in enumerate(data)])
    return _out(request.user)


def visible_exams(user: User) -> dict[str, str]:
    """Lower-cased title and slug -> slug of the app's exams the user can see something of."""
    slugs = Question.objects.visible_to(user).values("edition__exam").distinct()
    out = {}
    for slug, title in Exam.objects.filter(slug__in=slugs).values_list("slug", "title"):
        out[title.lower()] = out[slug.lower()] = slug
    return out


@router.put("/target-exams", response={200: ProfileOut, 422: Error})
def save_target_exams(request, data: list[TargetExamIn]):
    """Replaces the user's target exams (in this order). A name that is an exam the user can see in the app
    (its title or slug) is linked to it; others are kept as written."""
    if len(data) > MAX_ITEMS:
        return Status(422, {"detail": _("At most %(n)d exams.") % {"n": MAX_ITEMS}})
    exams = visible_exams(request.user)
    with transaction.atomic():
        request.user.target_exams.all().delete()
        TargetExam.objects.bulk_create([TargetExam(user=request.user, position=i, name=t.name, date=t.date,
                                                   exam_id=exams.get(t.name.lower())) for i, t in enumerate(data)])
    return _out(request.user)


@router.put("/time-zone", response={204: None})
def save_time_zone(request, data: TimeZoneIn):
    """Set by the app from the browser (not a setting the user sees): days in stats are the user's days."""
    Profile.objects.update_or_create(user=request.user, defaults={"time_zone": data.time_zone})
    return Status(204, None)


@router.post("/email", response={200: ProfileOut, 400: Error, 422: Error}, throttle=[PasswordCheckThrottle()])
def change_email(request, data: EmailIn):
    if not request.user.check_password(data.password):
        record(Kind.PASSWORD_CHECK_FAILED, request, to="change the e-mail")
        return Status(400, {"detail": _("Wrong password.")})
    email = data.email.strip()
    try:
        validate_email(email)
    except ValidationError:
        return Status(422, {"detail": _("Not a valid e-mail address.")})
    taken = User.objects.annotate(e=Lower("email")).filter(e=email.lower()).exclude(pk=request.user.pk).exists()
    if taken:
        return Status(422, {"detail": _("This e-mail is already used by another account.")})
    request.user.email = email
    request.user.save(update_fields=["email"])
    record(Kind.EMAIL_CHANGED, request)  # not the addresses: they're in the account
    return _out(request.user)


@router.post("/password", response={204: None, 400: Error, 422: Error}, throttle=[PasswordCheckThrottle()])
def change_password(request, data: PasswordIn):
    user = request.user
    if not user.check_password(data.current_password):
        record(Kind.PASSWORD_CHECK_FAILED, request, to="change the password")
        return Status(400, {"detail": _("Wrong current password.")})
    try:
        password_validation.validate_password(data.new_password, user)
    except ValidationError as e:
        return Status(422, {"detail": " ".join(e.messages)})
    user.set_password(data.new_password)
    user.save(update_fields=["password"])
    update_session_auth_hash(request, user)  # stay logged in here; other sessions of this user end
    record(Kind.PASSWORD_CHANGED, request)
    return Status(204, None)
