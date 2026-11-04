"""Editions imported before per-edition boards: the board their ingest source names for that edition, when it
differs from the exam's (POSCOMP: Fundatec from 2016, SBC before)."""
from django.db import migrations


def edition_boards(apps, schema_editor):
    from ingest.boards import BOARDS
    from ingest.sources import SOURCES

    ExamEdition, ExamBoard = apps.get_model("content", "ExamEdition"), apps.get_model("content", "ExamBoard")
    for name, source in SOURCES.items():
        for edition in ExamEdition.objects.filter(exam_id=name, board__isnull=True):
            slug = source.board_for(edition.edition)
            if slug and slug != source.board:
                short, full, url = BOARDS[slug]
                edition.board, _ = ExamBoard.objects.get_or_create(
                    slug=slug, defaults={"name": short, "full_name": full, "url": url})
                edition.save(update_fields=["board"])


class Migration(migrations.Migration):

    dependencies = [("content", "0005_exam_boards")]

    operations = [migrations.RunPython(edition_boards, migrations.RunPython.noop)]
