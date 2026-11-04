"""SubjectCard -> Card: a card schedules either a subject (exam questions) or one flashcard. (Resetting the
flashcard schedules is a separate migration: Postgres can't create this one's indexes after rows are deleted
in the same transaction.)"""
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("content", "0003_item_type"),
        ("study", "0003_personal_explanation"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RenameModel(old_name="SubjectCard", new_name="Card"),
        migrations.RenameIndex(model_name="card", new_name="study_card_user_id_3a947a_idx",
                               old_name="study_subje_user_id_17f256_idx"),
        migrations.RemoveConstraint(model_name="card", name="unique_user_subject_card"),
        migrations.AlterField(
            model_name="card",
            name="user",
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="cards",
                                    to=settings.AUTH_USER_MODEL),
        ),
        migrations.AlterField(
            model_name="card",
            name="subject",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                                    related_name="cards", to="content.subject",
                                    help_text="The subject reviewed by its exam questions (null for a flashcard's card)."),
        ),
        migrations.AddField(
            model_name="card",
            name="question",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                                    related_name="cards", to="content.question",
                                    help_text="The flashcard this card schedules (null for a subject's card)."),
        ),
        migrations.AddConstraint(
            model_name="card",
            constraint=models.CheckConstraint(
                condition=models.Q(subject__isnull=True) ^ models.Q(question__isnull=True),
                name="card_is_subject_xor_flashcard"),
        ),
        migrations.AddConstraint(
            model_name="card",
            constraint=models.UniqueConstraint(condition=models.Q(subject__isnull=False), fields=("user", "subject"),
                                               name="unique_user_subject_card"),
        ),
        migrations.AddConstraint(
            model_name="card",
            constraint=models.UniqueConstraint(condition=models.Q(question__isnull=False), fields=("user", "question"),
                                               name="unique_user_flashcard_card"),
        ),
    ]
