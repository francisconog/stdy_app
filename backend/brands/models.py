"""Brands: one platform, a look per teacher. A brand is picked by the host name the app was opened on
(brands/hosts.py); it sets the name, logo, icon and palette, and which decks the catalog lists (ExamEdition.brand).

A brand is not a security boundary: who may see a deck is still decided by AccessGrant and `visible_to`.
"""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.images import get_image_dimensions
from django.core.validators import FileExtensionValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from brands import colors

LOGO_MAX_BYTES = 1024 * 1024
ICON_MIN_PX = 192  # the smallest icon a phone's home screen asks for


def validate_logo_size(file):
    if file.size > LOGO_MAX_BYTES:
        raise ValidationError(_("This image is larger than 1 MB."))


def validate_icon_shape(file):
    """Square and big enough for a phone's home screen (a browser tab scales it down)."""
    width, height = get_image_dimensions(file)
    if not width:
        return  # not an image: ImageField (or the teacher's area) says so
    if width != height:
        raise ValidationError(_("The icon must be square: this one is %(width)s × %(height)s px.")
                              % {"width": width, "height": height})
    if width < ICON_MIN_PX:
        raise ValidationError(_("The icon is too small: at least %(min)s × %(min)s px (512 looks best).")
                              % {"min": ICON_MIN_PX})


def validate_host(value: str):
    if value != value.strip().lower() or ":" in value or "/" in value or " " in value:
        raise ValidationError(_("A host name in lower case, without port or path, e.g. amanda.localhost."))


class Brand(models.Model):
    host = models.CharField(max_length=253, unique=True, validators=[validate_host],
                            help_text="The host name students open, without port: amandapalacio.com.br, or "
                                      "amanda.localhost in development. It must also be in DJANGO_ALLOWED_HOSTS.")
    name = models.CharField(max_length=80, help_text="Shown in the top bar, the page title and the login page.")
    logo = models.ImageField(upload_to="brands/", blank=True,
                             validators=[FileExtensionValidator(["png", "jpg", "jpeg", "webp"]), validate_logo_size],
                             help_text="PNG, JPEG or WebP, up to 1 MB, on a transparent background; shown in "
                                       "the top bar and on the login page.")
    logo_dark = models.ImageField(upload_to="brands/", blank=True, verbose_name="logo for dark backgrounds",
                                  validators=[FileExtensionValidator(["png", "jpg", "jpeg", "webp"]),
                                              validate_logo_size],
                                  help_text="The logo in light colors, for the top bar (always dark) and the dark "
                                            "theme's login page. Without it, the logo is drawn there as a light "
                                            "silhouette.")
    icon = models.ImageField(upload_to="brands/", blank=True,
                             validators=[FileExtensionValidator(["png", "jpg", "jpeg", "webp"]), validate_logo_size,
                                         validate_icon_shape],
                             help_text="Square, at least 192 px (512 looks best), PNG, JPEG or WebP up to 1 MB: the "
                                       "browser tab and the phone's home screen. Without it, the brand's initial on "
                                       "its top bar's color.")
    accent = models.CharField(max_length=7, help_text="Links, buttons and selection in the light theme, e.g. #8c1b28.")
    accent_dark = models.CharField(max_length=7, help_text="The same in the dark theme: a light color, e.g. #c4a77d.")
    topbar = models.CharField(max_length=7, help_text="The bar at the top of every page, e.g. #4c1c24.")
    owners = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="brands",
                                    help_text="Teachers whose decks this brand lists. A deck takes its owner's brand "
                                              "when the owner has exactly one.")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.host})"

    def clean(self):
        self.accent, self.accent_dark, self.topbar = (c.strip().lower() for c in
                                                     (self.accent, self.accent_dark, self.topbar))
        problems = colors.problems(self.accent, self.accent_dark, self.topbar)
        if self.logo_dark and not self.logo:
            problems["logo_dark"] = _("Add the logo first: this is its version for dark backgrounds.")
        if problems:
            raise ValidationError(problems)

    def palette(self) -> dict[str, str]:
        return colors.palette(self.accent, self.accent_dark, self.topbar)

    @classmethod
    def only_one_of(cls, user_id) -> "Brand | None":
        """The owner's brand, when they have exactly one (their decks join it on their own)."""
        brands = list(cls.objects.filter(owners=user_id)[:2])
        return brands[0] if len(brands) == 1 else None
