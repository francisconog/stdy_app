"""Alerts (security #10): an e-mail to DJANGO_ALERT_EMAILS (settings.ADMINS) through the stack's SMTP server
(Amazon SES), each kind at most once an hour. Without addresses, alerts go to the app's log only.

What sets one off:
- failed logins: 20 from one address, or 10 for one username, within 15 minutes (`check_login_failures`), and
  logins refused for too many attempts (config/errors.py);
- an account made admin (audit/signals.py);
- server errors and suspicious requests (audit/errors.py).
The site or the server being down, a full disk and a failed backup are watched from the server (deploy/watch.sh,
deploy/backup.sh, through healthchecks.io), since the app can't report its own absence.
"""
import logging
import time
from datetime import timedelta

from django.conf import settings
from django.core.mail import mail_admins
from django.db import DatabaseError, transaction
from django.utils import timezone

log = logging.getLogger("stdy.alerts")

FAILURE_WINDOW = timedelta(minutes=15)
FAILURES_PER_ADDRESS = 20
FAILURES_PER_USERNAME = 10

_sent_here: dict[str, float] = {}  # per process: the fallback when the database is what's failing


def alert(key: str, subject: str, body: str, *, every: timedelta = timedelta(hours=1)) -> bool:
    """Sends `subject` and `body` unless an alert with this `key` went out within `every`. True if sent."""
    from audit.models import Event, Kind

    now = time.monotonic()
    if (last := _sent_here.get(key)) is not None and now - last < every.total_seconds():
        return False
    try:
        with transaction.atomic():
            if Event.objects.filter(kind=Kind.ALERT, detail__key=key, at__gte=timezone.now() - every).exists():
                _sent_here[key] = now
                return False
            Event.objects.create(kind=Kind.ALERT, detail={"key": key, "subject": subject})
    except DatabaseError:
        pass  # the database may be the problem: this process's memory still keeps it to one an hour
    _sent_here[key] = now
    log.warning("alert: %s", subject)
    if settings.ADMINS:
        try:
            mail_admins(subject, body)
        except Exception:
            log.exception("the alert e-mail couldn't be sent")
    return True


def check_login_failures(username: str, ip: str | None) -> None:
    """After a failed login: someone trying many passwords from one address, or many addresses on one account."""
    from audit.models import Event, Kind

    failed = Event.objects.filter(kind=Kind.LOGIN_FAILED, at__gte=timezone.now() - FAILURE_WINDOW)
    minutes = int(FAILURE_WINDOW.total_seconds() // 60)
    if ip and (n := failed.filter(ip=ip).count()) >= FAILURES_PER_ADDRESS:
        alert(f"login-address:{ip}", f"{n} failed logins from {ip}",
              f"{n} failed logins from {ip} in the last {minutes} minutes.\n\nSecurity events in the admin: "
              f"/admin/audit/event/?ip={ip}")
    if username and (n := failed.filter(username=username).count()) >= FAILURES_PER_USERNAME:
        alert(f"login-username:{username}", f"{n} failed logins as {username}",
              f"{n} failed logins as {username!r} in the last {minutes} minutes.\n\nSecurity events in the admin: "
              f"/admin/audit/event/?username={username}")
