"""The shared taxonomy (data/taxonomy.yaml): structure, POSCOMP compatibility, languages, GRE and Anki coverage."""
import json
from pathlib import Path

import pytest
import yaml

from ingest.core.taxonomy import TaxonomyError, load_taxonomy, summary
from ingest.paths import DEFAULT_DATA_DIR

FIXTURES = Path(__file__).parent / "fixtures"
TAXONOMY = DEFAULT_DATA_DIR / "taxonomy.yaml"
# items of the ETS content outline for the GRE Mathematics test, each must map to at least one subject
GRE_OUTLINE = [
    "differential calculus of one variable", "integral calculus of one variable",
    "differential calculus of several variables", "integral calculus of several variables",
    "calculus-based applications", "coordinate geometry", "trigonometry", "differential equations",
    "elementary algebra", "matrix algebra", "systems of linear equations", "vector spaces", "linear transformations",
    "characteristic polynomials", "eigenvalues and eigenvectors", "group theory", "theory of rings",
    "theory of modules", "field theory", "number theory", "sequences and series of numbers",
    "sequences and series of functions", "continuity, differentiability", "integrability",
    "elementary topology of R and R^n", "logic", "set theory", "combinatorics", "graph theory", "algorithms",
    "general topology", "geometry", "complex variables", "probability", "statistics", "numerical analysis",
]


@pytest.fixture(scope="module")
def tax():
    return load_taxonomy(TAXONOMY)


def test_valid_with_expected_counts(tax):
    s = summary(tax)
    assert (s["version"], s["languages"], s["fields"], s["courses"], s["subjects"], s["roots"]) == \
        (2, ["en", "pt"], 4, 36, 250, 50)
    assert s["by_exam"]["poscomp"] == 178 and s["by_exam"]["anki_cards"] == 37


def test_poscomp_v1_subjects_unchanged(tax):
    """Every v1 subject keeps its id, course and requires, so POSCOMP labels and the gold set stay valid."""
    v1_ids = (FIXTURES / "taxonomy_v1_subject_ids.txt").read_text().split()
    assert len(v1_ids) == 178 and all(i in tax.subjects for i in v1_ids)
    v1 = DEFAULT_DATA_DIR / "_stale" / "taxonomy_v1_poscomp.yaml"
    if v1.is_file():  # full structural comparison while the v1 file is around
        old = load_taxonomy(v1)
        for sid, s in old.subjects.items():
            new = tax.subjects[sid]
            assert (new.field, new.course, new.requires) == (s.field, s.course, s.requires), sid
            assert new.syllabus["poscomp"] == s.syllabus[""], sid
            assert new.names["pt"] == next(iter(s.names.values())), sid  # v1 names were Portuguese


def test_gold_labels_use_existing_subjects(tax):
    for gold in DEFAULT_DATA_DIR.glob("*/*/gold/*.json"):
        for label in json.loads(gold.read_text(encoding="utf-8"))["labels"]:
            for sid in [label["subject"], *label["secondary_subjects"]]:
                assert sid in tax.subjects, (gold.name, label["question"], sid)
                assert (tax.subjects[sid].field, tax.subjects[sid].course) == (label["field"], label["course"]) \
                    or sid != label["subject"]


def test_names_in_every_language(tax):
    for s in tax.subjects.values():
        assert s.names.get("en", "").strip() and s.names.get("pt", "").strip(), s.id
    assert tax.subjects["mat.al.autovalores"].name("pt") == "Autovalores e autovetores"
    assert tax.subjects["mat.al.autovalores"].course_name("en") == "Linear Algebra"


def test_every_gre_outline_item_is_covered(tax):
    phrases = {p for s in tax.subjects_for("gre_math") for p in s.syllabus["gre_math"]}
    assert set(GRE_OUTLINE) <= phrases, set(GRE_OUTLINE) - phrases


def test_every_anki_sub_deck_has_its_subject(tax):
    from ingest.sources.anki_cards import config

    for deck, sid in config.SUBJECTS.items():
        assert tax.subjects[sid].syllabus["anki_cards"] == (deck,), sid
        assert tax.subjects[sid].field == "dir" and tax.subjects[sid].course in ("dir.crim", "dir.lpe")
        assert tax.subjects[sid].name("pt") == deck
    assert [sid.split(".")[1] for sid in config.SUBJECTS.values()].count("lpe") == 31
    # the cards' Matéria (source_field)
    assert tax.resolve_field("CRIMINOLOGIA") == tax.resolve_field("LEGISLAÇÃO PENAL EXTRAVAGANTE") == "dir"


def test_resolve_field_in_both_languages(tax):
    assert {tax.resolve_field(t) for t in ("Mathematics", "MATEMáTICA", "Álgebra Linear", "Real Analysis")} == {"mat"}
    assert tax.resolve_field("Banco de Dados") == tax.resolve_field("Databases") == "tec"


def test_missing_name_and_cycle_rejected(tmp_path):
    bad = tmp_path / "taxonomy.yaml"
    bad.write_text(yaml.safe_dump({"version": 2, "languages": ["en", "pt"], "fields": [{
        "id": "x", "name": {"en": "X", "pt": "X"}, "courses": [{"id": "x.c", "name": {"en": "C", "pt": "C"}, "subjects": [
            {"id": "x.c.a", "name": {"en": "A"}, "syllabus": {}, "requires": ["x.c.b"]},
            {"id": "x.c.b", "name": {"en": "B", "pt": "B"}, "syllabus": {}, "requires": ["x.c.a"]}]}]}]}),
        encoding="utf-8")
    with pytest.raises(TaxonomyError, match="cycle") as err:
        load_taxonomy(bad)
    assert "x.c.a has no name in pt" in str(err.value)
