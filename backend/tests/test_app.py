"""Django side: custom user, import_ingest (idempotent, keeps app edits), licensing, API basics."""
from io import StringIO

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command

from content.models import Exam, ExamEdition, Figure, Label, License, Question, Subject
from tests.local_data import POSCOMP_2026, needs_data, require_data

pytestmark = pytest.mark.django_db


@pytest.fixture
def imported(settings, tmp_path):
    require_data(POSCOMP_2026, "exams/gre_math/exams/GR8767.json")
    settings.MEDIA_ROOT = tmp_path / "media"
    call_command("import_ingest", "--exam", "poscomp", "--edition", "2026", "--exam", "gre_math", "--edition", "GR8767",
                 stdout=StringIO())
    return settings


def test_custom_user_model():
    assert get_user_model()._meta.label == "accounts.User"


def test_import_taxonomy_exams_questions_figures_labels(imported):
    assert Subject.objects.count() == 250
    assert set(Subject.objects.get(id="mat.ar.series").requires.values_list("id", flat=True)) == {"mat.ar.sequencias"}
    edition = ExamEdition.objects.get(exam_id="poscomp", edition="2026")
    assert edition.questions.count() == 70 and edition.rights["status"] == "unknown"
    assert sorted(edition.questions.filter(annulled=True).values_list("number", flat=True)) == [9, 25]
    assert Figure.objects.filter(question__edition=edition).count() == 5
    assert all(f.file.storage.exists(f.file.name) for f in Figure.objects.all())
    assert Label.objects.filter(question__edition=edition).count() == 70
    gre = Question.objects.get(uid="gre_math-GR8767-28")
    assert gre.group == "GR8767-q28-30" and gre.stats["p_correct"] > 0
    assert (edition.exam.board.name, gre.edition.exam.board.full_name) == ("SBC", "Educational Testing Service")


def test_reimport_is_idempotent_and_keeps_app_edits(imported):
    q = Question.objects.get(uid="poscomp-2026-12")
    q.stem, q.locked = "edited in the app", True
    q.save()
    label = q.label
    label.subject_id, label.source, label.labeled_by = "mat.geo.plana", Label.Source.APP, "human"
    label.save()
    edition = q.edition
    edition.license = License.OWNED
    edition.save()
    from content.models import ExamBoard
    fgv = ExamBoard.objects.create(slug="fgv", name="FGV")
    Exam.objects.filter(slug="poscomp").update(board=fgv)  # changed in the admin
    counts = (Question.objects.count(), Label.objects.count(), Figure.objects.count())

    call_command("import_ingest", "--exam", "poscomp", "--edition", "2026", "--skip-taxonomy",
                 stdout=StringIO())

    assert (Question.objects.count(), Label.objects.count(), Figure.objects.count()) == counts
    q.refresh_from_db()
    assert q.stem == "edited in the app"
    assert q.label.subject_id == "mat.geo.plana"
    edition.refresh_from_db()
    assert edition.license == License.OWNED  # set from rights only when first created
    assert edition.exam.board == fgv  # the board set in the admin is kept


def test_licensing_fails_closed(imported):
    assert License.from_rights("restricted") == License.from_rights("unknown") == License.from_rights(None) == "private"
    assert License.from_rights("redistributable") == "public_domain"
    assert Question.objects.for_paid_decks().count() == 0 and Question.objects.shareable().count() == 0

    q = Question.objects.get(uid="poscomp-2026-01")
    q.license = License.SELLABLE
    q.save()
    assert list(Question.objects.for_paid_decks().values_list("uid", flat=True)) == ["poscomp-2026-01"]
    assert [q.uid for q in Question.objects.for_paid_decks()] == ["poscomp-2026-01"]  # instances, not just values
    owned = Question.objects.get(uid="poscomp-2026-02")
    owned.license = License.OWNED
    owned.save()
    assert "poscomp-2026-02" in Question.objects.shareable().values_list("uid", flat=True)
    assert "poscomp-2026-02" not in Question.objects.for_paid_decks().values_list("uid", flat=True)
    assert not Question.objects.filter(edition__exam_id="gre_math").for_paid_decks().exists()


def test_dry_run_saves_nothing(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    call_command("import_ingest", "--exam", "poscomp", "--edition", "2026", "--dry-run", stdout=StringIO())
    assert Question.objects.count() == Subject.objects.count() == 0
    assert not (tmp_path / "media").exists()


def test_api_health_auth_and_schema(client):
    assert client.get("/api/health").json() == {"status": "ok", "environment": settings.APP_ENV}
    assert client.get("/api/auth/me").status_code == 401
    get_user_model().objects.create_user("me", "me@example.com", "pw-123456789")
    client.login(username="me", password="pw-123456789")
    assert client.get("/api/auth/me").json() == {"id": 1, "username": "me", "email": "me@example.com",
                                                 "role": "student", "display_name": "me"} | {"id": client.get("/api/auth/me").json()["id"]}
    assert client.get("/api/openapi.json").status_code == 302  # the schema is for admins
    get_user_model().objects.create_superuser("boss", "boss@example.com", "pw-123456789")
    client.login(username="boss", password="pw-123456789")
    assert "/api/auth/me" in client.get("/api/openapi.json").json()["paths"]


def test_fresh_database_reuses_existing_figure_files(imported):
    media = imported.MEDIA_ROOT / "questions"
    before = sorted(p.name for p in media.rglob("*.png"))
    Question.objects.all().delete()  # a new database, same MEDIA_ROOT
    call_command("import_ingest", "--exam", "poscomp", "--edition", "2026", "--exam", "gre_math", "--edition", "GR8767",
                 "--skip-taxonomy", stdout=StringIO())
    assert sorted(p.name for p in media.rglob("*.png")) == before  # no "_AbC123x" suffixed copies
    assert all(f.file.name.endswith(f.ref.rsplit("/", 1)[-1]) for f in Figure.objects.all())


def test_a_changed_figure_gets_a_new_url(imported, tmp_path):
    # browsers cache figures for an hour; a picture fixed by hand keeps its file name, so its URL must change
    import shutil

    from django.conf import settings as django_settings

    data = tmp_path / "data"
    src = django_settings.INGEST_DATA_DIR / "exams" / "poscomp"
    (data / "exams" / "poscomp" / "raw" / "2026").mkdir(parents=True)  # editions are the folders under raw/
    (data / "exams" / "poscomp" / "exams").mkdir()
    shutil.copy(src / "exams" / "2026.json", data / "exams" / "poscomp" / "exams")
    shutil.copytree(src / "media" / "2026", data / "exams" / "poscomp" / "media" / "2026")
    figure = Figure.objects.filter(question__edition__edition="2026").first()
    before = figure.url
    assert "?v=" in before
    (data / "exams" / "poscomp" / figure.ref).write_bytes(b"\x89PNG fixed by hand")
    call_command("import_ingest", "--exam", "poscomp", "--edition", "2026", "--skip-taxonomy", "--data-dir", data,
                 stdout=StringIO())
    figure.refresh_from_db()
    assert figure.url != before and figure.url.split("?")[0] == before.split("?")[0]
    assert figure.file.read() == b"\x89PNG fixed by hand"


@needs_data("exams/poscomp/exams/2024.json", "exams/poscomp/exams/2005.json")
def test_new_editions_inherit_the_exams_owner_and_board(imported):
    from django.contrib.auth import get_user_model

    me = get_user_model().objects.create_user("francisco", role="owner")
    ExamEdition.objects.filter(exam_id="poscomp").update(owner=me)
    call_command("import_ingest", "--exam", "poscomp", "--edition", "2024", "--skip-taxonomy", stdout=StringIO())
    new = ExamEdition.objects.get(exam_id="poscomp", edition="2024")
    assert new.owner == me  # the owner of the exam's other editions
    assert new.effective_board.slug == "fundatec" and new.exam.board.slug == "sbc"  # Fundatec from 2016
    gre = ExamEdition.objects.get(exam_id="gre_math", edition="GR8767")
    assert gre.owner is None and gre.board is None  # editions already there are left alone
    other = get_user_model().objects.create_user("other", role="owner")
    call_command("import_ingest", "--exam", "poscomp", "--edition", "2005", "--skip-taxonomy", "--owner", "other",
                 stdout=StringIO())
    old = ExamEdition.objects.get(exam_id="poscomp", edition="2005")
    assert old.owner == other and old.board is None and old.effective_board.slug == "sbc"
