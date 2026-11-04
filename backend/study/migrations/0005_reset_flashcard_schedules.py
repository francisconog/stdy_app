"""Flashcard answers used to review their subject's card. Those reviews are dropped (the answers themselves
stay in study_attempt) and the subject cards left with no reviews are deleted, so flashcards start fresh, each
on its own card."""
from django.db import migrations


def reset_flashcard_schedules(apps, schema_editor):
    ReviewLog = apps.get_model("study", "ReviewLog")
    Card = apps.get_model("study", "Card")
    flashcard_logs = ReviewLog.objects.filter(attempt__question__edition__exam__item_type="flashcard")
    cards = set(flashcard_logs.values_list("card_id", flat=True))
    flashcard_logs.delete()
    Card.objects.filter(pk__in=cards, logs__isnull=True).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("study", "0004_card_per_subject_or_flashcard"),
    ]

    operations = [
        migrations.RunPython(reset_flashcard_schedules, migrations.RunPython.noop),
    ]
