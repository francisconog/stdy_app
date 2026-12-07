"""Give a user access to every edition (deck) of some exams, or to chosen editions:

    python manage.py grant_access --user teste --testing                 # everything, private content too
    python manage.py grant_access --user teste --exam poscomp --edition 2024 --edition 2026 --testing
    python manage.py grant_access --user ana@example.com --exam anki_cards --edition 1

Without --testing it's a normal grant: the student sees the shareable questions of those editions. --testing
(for test accounts) shows them whatever their license, private included; it doesn't exist in production
(APP_ENV). Drafts stay hidden either way.
Editions the user already has active access to are skipped. Revoke grants in the admin.
"""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q

from audit.events import record
from audit.models import Kind
from content.models import AccessGrant, Exam, ExamEdition


class Command(BaseCommand):
    help = __doc__.split("\n\n")[0]

    def add_arguments(self, parser):
        parser.add_argument("--user", required=True, help="username or e-mail")
        parser.add_argument("--exam", action="append", help="exam slug (repeatable; default: all exams)")
        parser.add_argument("--edition", action="append", help="edition id (repeatable; default: all editions)")
        parser.add_argument("--testing", action="store_true", help="test account: private content too")

    def handle(self, *args, user, exam, edition, testing, **options):
        if testing and not settings.TESTING_GRANTS:
            raise CommandError("testing access doesn't exist in production")
        account = get_user_model().objects.filter(Q(username=user) | Q(email__iexact=user), is_active=True).first()
        if account is None:
            raise CommandError(f"no active user {user!r}")
        if unknown := set(exam or []) - set(Exam.objects.values_list("slug", flat=True)):
            raise CommandError(f"unknown exam(s): {', '.join(sorted(unknown))}")
        editions = ExamEdition.objects.select_related("exam")
        if exam:
            editions = editions.filter(exam__in=exam)
        if edition:
            editions = editions.filter(edition__in=edition)
        if not editions.exists():
            raise CommandError("no editions match")
        source = AccessGrant.Source.TESTING if testing else AccessGrant.Source.MANUAL
        has = set(AccessGrant.objects.active().filter(user=account, source=source).values_list("edition", flat=True))
        new = [AccessGrant(user=account, edition=e, source=source) for e in editions if e.pk not in has]
        AccessGrant.objects.bulk_create(new)
        for grant in new:
            record(Kind.GRANT_GIVEN, grant=grant.pk, deck=grant.edition_id, name=str(grant.edition),
                   student=account.username, source=source, via="grant_access")
        self.stdout.write(self.style.SUCCESS(
            f"{account}: {len(new)} {source} grant(s) given, {editions.count() - len(new)} already in place."))
