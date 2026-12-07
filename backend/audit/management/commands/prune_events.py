"""Delete security events older than six months (audit/models.py, RETENTION_DAYS).

Run nightly by deploy/backup.sh as the database owner (`manage`): the app's own database user can't delete events.
"""
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from audit.models import RETENTION_DAYS, Event


class Command(BaseCommand):
    help = __doc__.split("\n\n")[0]

    def handle(self, *args, **options):
        deleted, _ = Event.objects.filter(at__lt=timezone.now() - timedelta(days=RETENTION_DAYS)).delete()
        self.stdout.write(f"{deleted} security event(s) older than {RETENTION_DAYS} days deleted.")
