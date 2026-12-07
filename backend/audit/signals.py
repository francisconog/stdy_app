"""Events Django reports itself: logins and logouts (the app's and the admin's), failed logins, and role changes
however they're made (the admin, a command, the shell)."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from accounts.models import Role
from audit.alerts import alert, check_login_failures
from audit.events import client_ip, record
from audit.models import Kind

User = get_user_model()


def _where(request) -> str:
    return "admin" if request is not None and request.path.startswith("/admin/") else "app"


@receiver(user_logged_in)
def logged_in(sender, request, user, **kwargs):
    record(Kind.LOGIN, request, user=user, via=_where(request))


@receiver(user_login_failed)
def login_failed(sender, credentials, request=None, **kwargs):
    username = str(credentials.get(User.USERNAME_FIELD, ""))[:150]  # Django has already hidden the password
    record(Kind.LOGIN_FAILED, request, username=username, via=_where(request))
    check_login_failures(username, client_ip(request) if request is not None else None)


@receiver(user_logged_out)
def logged_out(sender, request, user, **kwargs):
    if user is not None:
        record(Kind.LOGOUT, request, user=user)


@receiver(pre_save, sender=User)
def remember_role(sender, instance, update_fields=None, **kwargs):
    if update_fields is not None and "role" not in update_fields:
        instance._role_before = instance.role  # e.g. last_login on every login: no query
    elif instance.pk:
        instance._role_before = User.objects.filter(pk=instance.pk).values_list("role", flat=True).first()
    else:
        instance._role_before = None


@receiver(post_save, sender=User)
def role_changed(sender, instance, created, **kwargs):
    before = getattr(instance, "_role_before", None)
    if instance.role == before or (created and instance.role == Role.STUDENT):
        return
    # who made the change is in the admin's history (LogEntry) when it was made there
    record(Kind.ROLE_CHANGED, None, user=instance, before=before, after=instance.role)
    if instance.role == Role.ADMIN:
        alert(f"role-admin:{instance.pk}", f"{instance.username} is now an admin",
              f"The account {instance.username!r} became an admin (before: {before or 'new account'}).\n\n"
              "If that wasn't you or another admin, disable the account in the admin at once.",
              every=timedelta(0))  # every time
