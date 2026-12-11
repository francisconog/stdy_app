"""Security events (security #10): logins and failed logins, too many attempts, password and e-mail changes, role
changes, access given or revoked, deck and material uploads, who downloaded a material's PDF (it carries their
name), and the alerts they set off. Read-only in the admin, for admins.

The app's database user can add and read events, never change or delete them (deploy/db/app-role.sql), so code
run in the app can't hide what it did. `prune_events` removes them after RETENTION_DAYS, as the database owner.
"""
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models
from django.utils import timezone

# Six months: Brazil's Marco Civil da Internet (art. 15) asks an app run by a company to keep access records (the
# IP address, date and time of use) for six months; LGPD asks for nothing longer than needed.
RETENTION_DAYS = 183


class Kind(models.TextChoices):
    LOGIN = "login", "Logged in"
    LOGIN_FAILED = "login_failed", "Failed login"
    LOGOUT = "logout", "Logged out"
    THROTTLED = "throttled", "Too many attempts"
    PASSWORD_CHECK_FAILED = "password_check_failed", "Wrong password to change the account"
    PASSWORD_CHANGED = "password_changed", "Password changed"
    PASSWORD_LINK_SENT = "password_link_sent", "Set-password link sent"
    EMAIL_CHANGED = "email_changed", "E-mail changed"
    ROLE_CHANGED = "role_changed", "Role changed"
    GRANT_GIVEN = "grant_given", "Access given"
    GRANT_REVOKED = "grant_revoked", "Access revoked"
    DECK_UPLOADED = "deck_uploaded", "Deck uploaded"
    VERSION_UPLOADED = "version_uploaded", "New version uploaded"
    VERSION_APPLIED = "version_applied", "Version applied"
    VERSION_CANCELLED = "version_cancelled", "Version preview dropped"
    UPLOAD_REJECTED = "upload_rejected", "Upload rejected"
    MATERIAL_UPLOADED = "material_uploaded", "Material uploaded"
    MATERIAL_PDF_UPLOADED = "material_pdf_uploaded", "Material PDF uploaded"
    MATERIAL_DOWNLOADED = "material_downloaded", "Material PDF downloaded"
    BRAND_CHANGED = "brand_changed", "Brand changed"
    ALERT = "alert", "Alert sent"


class Event(models.Model):
    at = models.DateTimeField(default=timezone.now, db_index=True)
    kind = models.CharField(max_length=32, choices=Kind.choices)
    # Not a foreign key: deleting an account would have to update its events, which the app's user can't. The
    # username stays readable after the account is gone, for the six months.
    user_id = models.IntegerField(null=True, blank=True, help_text="Who did it, when logged in")
    username = models.CharField(max_length=150, blank=True,
                                help_text="Their username then; for a failed login, the one that was tried")
    ip = models.GenericIPAddressField(null=True, blank=True, help_text="The client's address (deploy/: two proxies)")
    detail = models.JSONField(default=dict, blank=True, encoder=DjangoJSONEncoder)

    class Meta:
        db_table = "audit_event"  # named in deploy/db/app-role.sql: the app may only add and read here
        ordering = ["-at"]
        indexes = [models.Index(fields=["kind", "at"]), models.Index(fields=["ip", "at"]),
                   models.Index(fields=["username", "at"])]

    def __str__(self):
        return f"{self.at:%Y-%m-%d %H:%M:%S} {self.kind} {self.username or '-'}"
