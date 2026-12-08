"""Give a user access to a teacher's whole catalog, to every edition (deck) of some exams, or to chosen editions:

    python manage.py grant_access --user stu --catalog amanda --level 2   # a teacher's catalog, at a level
    python manage.py grant_access --user teste --testing                 # everything, private content too
    python manage.py grant_access --user teste --exam poscomp --edition 2024 --edition 2026 --testing
    python manage.py grant_access --user ana@example.com --exam anki_cards --edition 1

--catalog gives a subscription to the teacher's catalog (every deck they own, decks published later included) at
--level (1 flashcards, 2 adds materials, 3 adds schedules; default 1); it's skipped if the user already has that
catalog at that level or above. Without --catalog it's one grant per edition (flashcards only): the student sees
the shareable questions of those editions. --testing (for test accounts, per edition) shows them whatever their
license, private included; it doesn't exist in production (APP_ENV). Drafts stay hidden either way.
Editions the user already has active access to are skipped. Revoke grants in the admin.
"""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q

from audit.events import record
from audit.models import Kind
from content.models import AccessGrant, Exam, ExamEdition


def find_user(value: str):
    return get_user_model().objects.filter(Q(username=value) | Q(email__iexact=value), is_active=True).first()


class Command(BaseCommand):
    help = __doc__.split("\n\n")[0]

    def add_arguments(self, parser):
        parser.add_argument("--user", required=True, help="username or e-mail")
        parser.add_argument("--catalog", help="a teacher's username or e-mail: their whole catalog")
        parser.add_argument("--level", type=int, choices=AccessGrant.Level.values, default=AccessGrant.Level.FLASHCARDS,
                            help="with --catalog: 1 flashcards, 2 adds materials, 3 adds schedules")
        parser.add_argument("--exam", action="append", help="exam slug (repeatable; default: all exams)")
        parser.add_argument("--edition", action="append", help="edition id (repeatable; default: all editions)")
        parser.add_argument("--testing", action="store_true", help="test account: private content too")

    def handle(self, *args, user, catalog, level, exam, edition, testing, **options):
        if testing and not settings.TESTING_GRANTS:
            raise CommandError("testing access doesn't exist in production")
        account = find_user(user)
        if account is None:
            raise CommandError(f"no active user {user!r}")
        if catalog:
            if exam or edition or testing:
                raise CommandError("--catalog gives the whole catalog: no --exam, --edition or --testing")
            return self.catalog(account, catalog, level)
        if level != AccessGrant.Level.FLASHCARDS:
            raise CommandError("--level is for a catalog: one edition's access is flashcards only")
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

    def catalog(self, account, catalog: str, level: int):
        teacher = find_user(catalog)
        if teacher is None or not teacher.is_owner:
            raise CommandError(f"no active content owner {catalog!r}")
        if account == teacher:
            raise CommandError("that's the teacher's own catalog")
        if AccessGrant.objects.active().filter(user=account, teacher=teacher, level__gte=level).exists():
            self.stdout.write(f"{account} already has {teacher}'s catalog at level {level} or above.")
            return
        grant = AccessGrant.objects.create(user=account, teacher=teacher, level=level)
        record(Kind.GRANT_GIVEN, grant=grant.pk, catalog=teacher.pk, name=grant.target, level=level,
               student=account.username, source=grant.source, via="grant_access")
        self.stdout.write(self.style.SUCCESS(f"{account}: {teacher}'s catalog given at level {level}."))
