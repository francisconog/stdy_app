"""Erase one user's study history: answers, schedules (FSRS cards and reviews), sessions, and per-question
counters, flags and repeat queue. The user's own explanations are kept (they're writing, not statistics), and
nothing else changes: the account, its role, its access grants, and all content stay.

    python manage.py reset_study_data --user teste            # asks for confirmation
    python manage.py reset_study_data --user teste --yes

Meant for test accounts, or to clean up after testing with a real one. It can't be undone: back the database
up first if in doubt (pg_dump).
"""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from study.models import Attempt, Card, QuestionRecord, ReviewLog, StudySession


class Command(BaseCommand):
    help = __doc__.split("\n\n")[0]

    def add_arguments(self, parser):
        parser.add_argument("--user", required=True, help="username")
        parser.add_argument("--yes", action="store_true", help="don't ask for confirmation")

    def handle(self, *args, user, yes, **options):
        try:
            account = get_user_model().objects.get(username=user)
        except get_user_model().DoesNotExist:
            raise CommandError(f"no user {user!r}") from None
        counts = {"answers": Attempt.objects.filter(user=account).count(),
                  "reviews": ReviewLog.objects.filter(user=account).count(),
                  "schedules": Card.objects.filter(user=account).count(),
                  "sessions": StudySession.objects.filter(user=account).count(),
                  "question records": QuestionRecord.objects.filter(user=account).count()}
        summary = ", ".join(f"{n} {what}" for what, n in counts.items())
        if not yes and input(f"Erase {account}'s study history ({summary})? Type the username to confirm: ") != user:
            raise CommandError("cancelled")
        with transaction.atomic():
            ReviewLog.objects.filter(user=account).delete()
            Card.objects.filter(user=account).delete()
            Attempt.objects.filter(user=account).delete()
            StudySession.objects.filter(user=account).delete()
            records = QuestionRecord.objects.filter(user=account)
            kept = records.exclude(explanation="")
            records.filter(explanation="").delete()
            kept.update(times_seen=0, times_correct=0, first_seen_at=None, last_seen_at=None, last_correct=None,
                        flagged=False, repeat_requested_at=None)
        self.stdout.write(self.style.SUCCESS(f"Erased {account}'s study history ({summary}); "
                                             f"{kept.count()} own explanation(s) kept."))
