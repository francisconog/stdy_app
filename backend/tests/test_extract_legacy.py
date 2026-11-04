"""POSCOMP 2002-2015 layout extraction: text repairs and question detection on the older booklets."""
import pymupdf
import pytest

from ingest import sources
from ingest.core import layout
from ingest.core.text import fix_text
from ingest.sources.poscomp import config, legacy

PATHS = sources.get("poscomp").paths()


def test_latex_accents_and_ligatures():
    assert fix_text("fun¸c˜ao ´e cont´ınua; aﬁrma¸c˜ao; ConÆra") == "função é contínua; afirmação; Confira"


def test_inline_alternatives_split():
    assert layout.split_inline_alternatives("A) -2 (b) -1 (c) 1 (d) 2 (e) 3") == ["A) -2", "(b) -1", "(c) 1", "(d) 2", "(e) 3"]
    assert layout.split_inline_alternatives("a) Uma restrição (b) do modelo") == ["a) Uma restrição", "(b) do modelo"]
    assert layout.split_inline_alternatives("O conjunto (a) é finito") == ["O conjunto (a) é finito"]


@pytest.mark.parametrize("year, style", [(2005, "numbered"), (2009, "questao"), (2013, "spaced"), (2015, "questao")])
def test_all_70_questions_found(year, style):
    [pdf] = legacy.booklets(PATHS.raw(str(year)))
    rows = layout.document_rows(pymupdf.open(pdf))
    found_style, headers = layout.find_headers(rows, config.HEADER_STYLES, 1)
    assert (found_style, sorted(headers)) == (style, list(range(1, 71)))


def test_overlapping_chunks_deduplicated():
    # 2009 draws text in chunks that overlap by one character ("Ques" + "stão")
    [pdf] = legacy.booklets(PATHS.raw("2009"))
    texts = [r.text for page in pymupdf.open(pdf) for r in layout.page_rows(page)]
    assert any(t.startswith("Questão 38.") for t in texts)
    assert not any("Quesstão" in t for t in texts)
