"""Anki decks (anki_cards): .apkg reading, HTML -> Markdown, verdicts, extract/parse, deck labels, import with the
explanation. Uses a small synthetic deck; the real one is only checked when it is present."""
import json
import shutil
import sqlite3
import zipfile
from io import StringIO
from pathlib import Path

import pytest

from ingest import sources
from ingest.core.label import Context, import_labels
from ingest.core.taxonomy import load_taxonomy
from ingest.paths import DEFAULT_DATA_DIR, read_json, write_json
from ingest.sources.anki_cards import config, safe_name, split_verdict, subdeck
from ingest.sources.anki_cards.apkg import STYLE_TAGS
from ingest.sources.anki_cards.apkg import CELL_BREAK, Package, PackageError, html_to_markdown
from ingest.sources.base import ExtractOptions

ANKI = sources.get("anki_cards")
ROOT = "CRIMINOLOGIA - @amandapalaciomn"
PNG = b"\x89PNG\r\n\x1a\nfake image"


def make_apkg(path: Path, notes: list[tuple[int, str, list[str]]], media: dict[str, bytes] | None = None,
              legacy: bool = True) -> Path:
    """notes: (note id, sub-deck, [Matéria, Assertiva, Fundamentação]) in the schema-11 layout Anki exports."""
    db_path = path.with_suffix(".sqlite")
    db = sqlite3.connect(db_path)
    db.executescript("CREATE TABLE col (models TEXT, decks TEXT);"
                     "CREATE TABLE notes (id INTEGER, guid TEXT, mid INTEGER, tags TEXT, flds TEXT);"
                     "CREATE TABLE cards (id INTEGER, nid INTEGER, did INTEGER, odid INTEGER, ord INTEGER);")
    fields = [{"name": n, "ord": i} for i, n in enumerate([config.AREA_FIELD, config.STATEMENT_FIELD,
                                                           config.ANSWER_FIELD])]
    decks = {"1": {"name": "Default"}, "10": {"name": ROOT}}
    for i, sub in enumerate(sorted({sub for _, sub, _ in notes}), 11):
        decks[str(i)] = {"name": f"{ROOT}::{sub}"}
    deck_id = {d["name"].split("::")[-1]: int(k) for k, d in decks.items()}
    db.execute("INSERT INTO col VALUES (?, ?)", (json.dumps({"77": {"name": "00. APMN", "flds": fields}}),
                                                 json.dumps(decks)))
    for nid, sub, values in notes:
        db.execute("INSERT INTO notes VALUES (?, ?, 77, '', ?)", (nid, f"g{nid}", "\x1f".join(values)))
        db.execute("INSERT INTO cards VALUES (?, ?, ?, 0, 0)", (nid + 1, nid, deck_id[sub]))
    db.commit()
    db.close()
    media = media or {}
    with zipfile.ZipFile(path, "w") as z:
        z.write(db_path, "collection.anki21" if legacy else "collection.anki2")
        if not legacy:
            z.writestr("collection.anki21b", b"zstd data")
        z.writestr("media", json.dumps({str(i): name for i, name in enumerate(media)}))
        for i, data in enumerate(media.values()):
            z.writestr(str(i), data)
    db_path.unlink()
    return path


NOTES = [  # deliberately out of id order: questions are numbered by note id
    (300, "Ideologia e Sistema Penal", ["CRIMINOLOGIA", "Terceira assertiva. CERTO ou ERRADO.",
                                        "CERTO.<div><br></div><div>Veja:</div><div><img src=\"nova defesa.png\"></div>"]),
    (100, "Teorias Criminológicas", [
        "CRIMINOLOGIA",
        'O&nbsp;<span style="font-style: italic;">labelling approach</span>&nbsp;é etiológico. CERTO ou ERRADO.',
        'ERRADO.&nbsp;<div><br></div><div><b><span style="color: red">Seletivo </span></b>e social.</div>']),
    (200, "Sub-deck sem matéria", ["CRIMINOLOGIA", "Segunda assertiva. CERTO ou ERRADO.", "<b>CERTO.</b> Sim."]),
]


@pytest.fixture
def data_dir(tmp_path):
    root = tmp_path / "data"
    (root / "flashcards" / "anki_cards" / "raw" / "1").mkdir(parents=True)
    shutil.copy(DEFAULT_DATA_DIR / "taxonomy.yaml", root / "taxonomy.yaml")
    make_apkg(root / "flashcards" / "anki_cards" / "raw" / "1" / "deck.apkg", NOTES, {"nova defesa.png": PNG})
    return root


@pytest.fixture
def parsed(data_dir):
    paths = ANKI.paths(data_dir)
    ANKI.extract("1", paths, ExtractOptions())
    exam = ANKI.parse("1", paths)
    write_json(paths.exam("1"), exam)
    return paths, exam


@pytest.mark.parametrize("html, markdown", [
    ("a<div>b</div><div><br></div><div>c</div>", "a\n\nb\n\nc"),
    ("<b>bold </b>and<i> italic</i>", "**bold** and *italic*"),
    ('<span style="font-weight: bold;">x</span> <span style="font-style: italic">y</span>', "**x** *y*"),
    ("<b>one<br>two</b>", "**one**\n\n**two**"),
    ("<i>a, </i><b><i>b</i></b><i>, c</i>", "*a,* ***b**, c*"),  # </i><b><i> is just <b>
    ("<b>a</b><b>b</b> <b> </b>", "**ab**"),
    ("2 * 3&nbsp;=&nbsp;6", r"2 \* 3 = 6"),
    ("<ul><li>um</li><li>dois</li></ul>", "- um\n\n- dois"),
    ("<style>.x{}</style>texto", "texto"),
    ("<ol><li>um</li><li>dois</li></ol><ul><li>três</li></ul>", "1. um\n\n2. dois\n\n- três"),
    ("art. 2<sup>o</sup>, 10<sup>2</sup> m, 1<sup>a</sup> fase", "art. 2º, 10² m, 1ª fase"),
    ("<div><sup>Quadro: Legislação Bizurada, 2023.</sup></div>", "*Quadro: Legislação Bizurada, 2023.*"),
    ('ver <a href="https://www.planalto.gov.br/ccivil_03/leis/l9503.htm"><b>Lei nº 9.503</b></a>.',
     "ver [**Lei nº 9.503**](https://www.planalto.gov.br/ccivil_03/leis/l9503.htm)."),
    ('<a href="javascript:x()">texto</a> e <a href="#x">outro</a>', "texto e outro"),
    ("a &lt;b e &gt; 18 anos<div>&gt; 21 anos</div><div># 1</div>", r"a \<b e > 18 anos" + "\n\n" + r"\> 21 anos" + "\n\n" + r"\# 1"),
])
def test_html_to_markdown(html, markdown):
    assert html_to_markdown(html) == markdown


@pytest.mark.parametrize("html, markdown", [
    # a header row of <th> cells; a cell's lines are joined with CELL_BREAK, emphasis closed on each line
    ("<table><thead><tr><th>EFEITOS</th><th>PENAS</th></tr></thead><tbody><tr>"
     "<td><b>- indenizar;</b><br>• juiz fixa</td><td>prazo: <b>1 a<br>6 meses</b></td></tr></tbody></table>",
     f"| EFEITOS | PENAS |\n| --- | --- |\n| **- indenizar;**{CELL_BREAK}• juiz fixa | prazo: **1 a**{CELL_BREAK}**6 meses** |"),
    # no header row: an empty one (the frontend hides it); short rows padded; "|" escaped
    ("<table><tr><td><b>AÇÃO PENAL:</b></td><td>Pública | incondicionada</td></tr><tr><td>só</td></tr></table>",
     "|  |  |\n| --- | --- |\n| **AÇÃO PENAL:** | Pública \\| incondicionada |\n| só |  |"),
    # one column: a box around a note -> a quote
    ("antes<table><tr><th>MECETE:</th></tr><tr><td>1) <b>ORganizações</b><br>2) TEstemunhas</td></tr></table>depois",
     "antes\n\n> MECETE:\n>\n> 1) **ORganizações**\n>\n> 2) TEstemunhas\n\ndepois"),
    # a table inside a cell becomes lines; a table inside emphasis keeps its shape
    ("<table><tr><td>a</td><td><table><tr><td>x</td><td>y</td></tr></table></td></tr></table>",
     f"|  |  |\n| --- | --- |\n| a | x — y |"),
    ("<b>Quadro:<table><tr><td>a</td><td>b</td></tr></table></b>", "**Quadro:**\n\n|  |  |\n| --- | --- |\n| a | b |"),
    ("<table><tr><td></td></tr></table>texto", "texto"),  # empty tables vanish
])
def test_tables(html, markdown):
    assert html_to_markdown(html) == markdown


def test_images_inside_table_cells():
    md = html_to_markdown('<table><tr><td>Mapa</td><td><img src="m.png"> legenda</td></tr></table>',
                          lambda src: f"images/{src}")
    assert md == f"|  |  |\n| --- | --- |\n| Mapa | ![](images/m.png){CELL_BREAK}legenda |"


def test_media_and_sub_deck_names():
    assert safe_name("Captura de Tela 2023-11-29 a\u0300s 16.07.11.png") == "Captura_de_Tela_2023-11-29_as_16.07.11.png"
    assert safe_name("nova defesa.png") == "nova_defesa.png" and safe_name("MODELOS.png") == "MODELOS.png"
    assert subdeck("X::Lei de Interceptação Telefônica -  Lei nº 9.296/96") == "Lei de Interceptação Telefônica - Lei nº 9.296/96"


def test_images_use_the_given_link_or_a_placeholder():
    assert html_to_markdown('<img src="a b.png">', lambda src: "images/a_b.png") == "![](images/a_b.png)"
    assert html_to_markdown('x <img src="gone.png">') == "x [imagem não encontrada: gone.png]"


@pytest.mark.parametrize("text, verdict, rest", [
    ("ERRADO.\n\nPara o **labelling**", "ERRADO", "Para o **labelling**"),
    ("**ERRADO.** Para o", "ERRADO", "Para o"),
    ("ERRADO.\n\n**As teorias** x", "ERRADO", "**As teorias** x"),  # the next paragraph keeps its bold
    ("**ERRADO. A família** é", "ERRADO", "**A família** é"),
    ("**ERRADO**. Texto", "ERRADO", "Texto"),
    ("Certo! ![](images/a.png)", "CERTO", "![](images/a.png)"),
    ("CERTO", "CERTO", ""),
    ("Talvez. x", "TALVEZ", "Talvez. x"),
])
def test_split_verdict(text, verdict, rest):
    assert split_verdict(text) == (verdict, rest)


def test_package_reads_notes_decks_and_media(tmp_path):
    package = Package(make_apkg(tmp_path / "d.apkg", NOTES, {"nova defesa.png": PNG}))
    assert [n.id for n in package.notes] == [100, 200, 300]
    assert package.notes[0].deck == f"{ROOT}::Teorias Criminológicas"
    assert package.notes[0].fields[config.AREA_FIELD] == "CRIMINOLOGIA"
    assert package.media("nova defesa.png") == PNG and package.media("other.png") is None


def test_new_format_only_asks_for_a_legacy_export(tmp_path):
    with pytest.raises(PackageError, match="Support older Anki versions"):
        Package(make_apkg(tmp_path / "d.apkg", NOTES, legacy=False))


def test_extract_writes_cards_images_and_deck_labels(capsys, parsed):
    paths, _ = parsed
    raw = paths.raw("1")
    cards = read_json(raw / "cards.json")["cards"]
    assert [(c["number"], c["note_id"]) for c in cards] == [(1, 100), (2, 200), (3, 300)]
    assert (raw / "images" / "nova_defesa.png").read_bytes() == PNG
    assert read_json(raw / "deck_labels.json") == [
        {"question": 1, "subject": "dir.crim.teorias", "secondary_subjects": [], "confidence": "high",
         "rationale": "Anki sub-deck: Teorias Criminológicas", "gap": None},
        {"question": 3, "subject": "dir.crim.ideologia", "secondary_subjects": [], "confidence": "high",
         "rationale": "Anki sub-deck: Ideologia e Sistema Penal", "gap": None}]
    assert "'Sub-deck sem matéria' (1 cards) has no subject" in capsys.readouterr().err
    ANKI.extract("1", paths, ExtractOptions())  # outputs exist: nothing redone without --force
    assert "cards.json exists; skipped" in capsys.readouterr().err


def test_parse_builds_certo_errado_questions(parsed):
    _, exam = parsed
    meta, (q1, q2, q3) = exam["exam"], exam["questions"]
    assert (meta["exam"], meta["title"], meta["edition"], meta["year"]) == ("anki_cards", "Anki Card", "1", None)
    assert meta["rights"]["status"] == "restricted" and "Todos os direitos reservados" in meta["rights"]["notice"]
    assert (meta["n_questions"], meta["n_alternatives"], meta["sections"]) == (3, 2, {"1": [1, 3]})
    assert [q["uid"] for q in exam["questions"]] == ["anki_cards-1-001", "anki_cards-1-002", "anki_cards-1-003"]
    assert q1["stem"] == "O *labelling approach* é etiológico."  # "CERTO ou ERRADO." is the alternatives
    assert q1["alternatives"] == [{"letter": "A", "text": "Certo"}, {"letter": "B", "text": "Errado"}]
    assert (q1["kind"], q1["answer"], q2["answer"], q3["answer"]) == ("single_choice", "B", "A", "A")
    assert q1["explanation"] == '<span class="c-red">**Seletivo**</span> e social.' and q2["explanation"] == "Sim."
    assert q1["source_field"] == "CRIMINOLOGIA" and not q1["warnings"] and not q1["figures"]
    assert q2["warnings"] == []  # no subject is fine: flashcards are scheduled per card
    assert q3["figures"] == [{"path": "media/1/nova_defesa.png", "caption": ""}]
    assert q3["explanation"] == "Veja:\n\n![](media/1/nova_defesa.png)"


def test_unknown_verdict_leaves_the_answer_empty(tmp_path):
    root = tmp_path / "data"
    (root / "flashcards" / "anki_cards" / "raw" / "1").mkdir(parents=True)
    make_apkg(root / "flashcards" / "anki_cards" / "raw" / "1" / "d.apkg",
              [(1, "Teorias Criminológicas", ["CRIMINOLOGIA", "Assertiva.", "Depende do caso."])])
    paths = ANKI.paths(root)
    ANKI.extract("1", paths, ExtractOptions())
    [q] = ANKI.parse("1", paths)["questions"]
    assert q["answer"] is None and q["explanation"] == "Depende do caso."
    assert q["warnings"] == ["no answer: the Fundamentação starts with 'DEPENDE', expected CERTO or ERRADO"]


def test_deck_labels_import_as_human(parsed):
    paths, exam = parsed
    ctx = Context(ANKI, paths, load_taxonomy(paths.taxonomy))
    import_labels(ctx, "1", paths.raw("1") / "deck_labels.json", as_human=True)
    labels = {l["question"]: l for l in read_json(paths.labels("1"))["labels"]}
    assert set(labels) == {1, 3}
    assert (labels[3]["field"], labels[3]["course"], labels[3]["subject"]) == ("dir", "dir.crim", "dir.crim.ideologia")
    assert labels[3]["labeled_by"] == "human" and labels[3]["confidence"] == "high"  # not capped for figures


@pytest.mark.django_db
def test_import_sets_the_explanation_and_keeps_app_edits(parsed, settings, tmp_path):
    from django.contrib.auth import get_user_model
    from django.core.management import call_command
    from django.test import Client

    from content.models import ExamEdition, License, Question

    paths, _ = parsed
    settings.MEDIA_ROOT = tmp_path / "media"
    ctx = Context(ANKI, paths, load_taxonomy(paths.taxonomy))
    import_labels(ctx, "1", paths.raw("1") / "deck_labels.json", as_human=True)
    call_command("import_ingest", "--exam", "anki_cards", "--data-dir", str(paths.root), stdout=StringIO())

    assert ExamEdition.objects.get(exam_id="anki_cards", edition="1").license == License.PRIVATE
    q1, q3 = Question.objects.get(uid="anki_cards-1-001"), Question.objects.get(uid="anki_cards-1-003")
    assert q1.explanation == '<span class="c-red">**Seletivo**</span> e social.' and q1.label.subject_id == "dir.crim.teorias"
    assert q3.figures.count() == 1

    owner = get_user_model().objects.create_user("owner", password="x", role="admin")
    client = Client()
    client.force_login(owner)
    assert client.get(f"/api/questions/{q3.uid}").json()["has_explanation"] is True
    default = client.get(f"/api/questions/{q3.uid}/explanation").json()["default"]
    assert "](/media/questions/anki_cards/1/nova_defesa.png?v=" in default  # figure links work there too

    q1.explanation, q1.explanation_updated_by = "edited in the app", owner
    q1.save()
    call_command("import_ingest", "--exam", "anki_cards", "--data-dir", str(paths.root), "--skip-taxonomy",
                 stdout=StringIO())
    q1.refresh_from_db()
    assert q1.explanation == "edited in the app"


REAL = DEFAULT_DATA_DIR / "flashcards" / "anki_cards" / "raw"


@pytest.mark.parametrize("edition, deck, n, n_certo, n_errado, n_images, n_tables", [
    ("1", "CRIMINOLOGIA", 190, 82, 108, 14, 0),
    ("2", "LEGISLA", 932, 318, 613, 143, 109),  # one card is "CONTRADITÓRIO": no answer
])
def test_real_deck(tmp_path, edition, deck, n, n_certo, n_errado, n_images, n_tables):
    found = [p for p in (REAL / edition).glob("*.apkg") if deck in p.name] if (REAL / edition).is_dir() else []
    if not found:
        pytest.skip(f"the {deck} deck is not in data/flashcards/anki_cards/raw/{edition}")
    raw = tmp_path / "flashcards" / "anki_cards" / "raw" / edition
    raw.mkdir(parents=True)
    shutil.copy(found[0], raw)
    paths = ANKI.paths(tmp_path)
    ANKI.extract(edition, paths, ExtractOptions())
    questions = ANKI.parse(edition, paths)["questions"]
    answers = [q["answer"] for q in questions]
    assert (len(questions), answers.count("A"), answers.count("B")) == (n, n_certo, n_errado)
    assert [q["warnings"] for q in questions if q["warnings"]] == [[
        "no answer: the Fundamentação starts with 'CONTRADITÓRIO', expected CERTO or ERRADO"]] * (n - n_certo - n_errado)
    assert sum(len(q["figures"]) for q in questions) == n_images
    assert all((paths.exam_dir / f["path"]).is_file() and f["path"].isascii() for q in questions for f in q["figures"])
    assert sum("| --- |" in q["explanation"] for q in questions) == n_tables
    assert not any(t in STYLE_TAGS.sub("", q["explanation"]) for q in questions for t in ("<td", "<tr", "<table", "</"))
    assert len(read_json(raw / "deck_labels.json")) == n  # every sub-deck has its subject


@pytest.mark.parametrize("deck, title", [
    ("CRIMINOLOGIA - @amandapalaciomn::Teorias Criminológicas", "Criminologia"),
    ("LEGISLAÇÃO PENAL EXTRAVAGANTE - @amandapalaciomn", "Legislação Penal Extravagante"),
    ("DIREITO DO TRABALHO E PROCESSO DO TRABALHO", "Direito do Trabalho e Processo do Trabalho"),
    ("DIREITO PENAL II | @autora", "Direito Penal II"),
    ("Direito Civil (parte geral)", "Direito Civil (parte geral)"),  # mixed case: kept as written
])
def test_deck_title(deck, title):
    from ingest.sources.anki_cards import deck_title

    assert deck_title(deck) == title


def test_parse_names_the_edition_after_the_deck(parsed):
    _, exam = parsed
    assert exam["exam"]["edition_title"] == "Criminologia"
