"""POSCOMP 2002-2015 layout extraction: text repairs and question detection on the older booklets."""
import pymupdf
import pytest

from ingest import sources
from ingest.core import layout
from ingest.core.figures import FIGURE_LINK, _find_anchor, insert_pdf_figures, replace_pdf_figures
from ingest.core.text import fix_text
from ingest.sources.poscomp import config, legacy
from tests.local_data import needs_data, require_data

PATHS = sources.get("poscomp").paths()


def test_latex_accents_and_ligatures():
    assert fix_text("fun¸c˜ao ´e cont´ınua; aﬁrma¸c˜ao; ConÆra") == "função é contínua; afirmação; Confira"


def test_inline_alternatives_split():
    assert layout.split_inline_alternatives("A) -2 (b) -1 (c) 1 (d) 2 (e) 3") == ["A) -2", "(b) -1", "(c) 1", "(d) 2", "(e) 3"]
    assert layout.split_inline_alternatives("a) Uma restrição (b) do modelo") == ["a) Uma restrição", "(b) do modelo"]
    assert layout.split_inline_alternatives("O conjunto (a) é finito") == ["O conjunto (a) é finito"]


@pytest.mark.parametrize("year, style", [(2005, "numbered"), (2009, "questao"), (2013, "spaced"), (2015, "questao")])
def test_all_70_questions_found(year, style):
    require_data(f"exams/poscomp/raw/{year}")
    [pdf] = legacy.booklets(PATHS.raw(str(year)))
    rows = layout.document_rows(pymupdf.open(pdf))
    found_style, headers = layout.find_headers(rows, config.HEADER_STYLES, 1)
    assert (found_style, sorted(headers)) == (style, list(range(1, 71)))


@needs_data("exams/poscomp/raw/2009")
def test_overlapping_chunks_deduplicated():
    # 2009 draws text in chunks that overlap by one character ("Ques" + "stão")
    [pdf] = legacy.booklets(PATHS.raw("2009"))
    texts = [r.text for page in pymupdf.open(pdf) for r in layout.page_rows(page)]
    assert any(t.startswith("Questão 38.") for t in texts)
    assert not any("Quesstão" in t for t in texts)


def test_figure_anchor_tolerates_cleaned_up_text():
    md = "QUESTÃO 10 – Considere o gráfico da função f : [a, e] → R a seguir.\n\nCom relação a x² + y²"
    # the raw PDF block: question number alone, ligature, "→R" glued
    assert md[:_find_anchor("10\nConsidere o gráﬁco da função f : [a, e] →R a seguir.", md, 0)].endswith("a seguir")
    assert md[:_find_anchor("relação a x2 + y2", md, 0)].endswith("y²")
    assert _find_anchor("Considere o gráfico da função", md, 45) is None  # only searched forward
    assert _find_anchor("→R a", md, 0) is None  # too short to place loosely


def _markdown_2013():
    require_data("exams/poscomp/raw/2013")
    [pdf] = legacy.booklets(PATHS.raw("2013"))
    rows = layout.document_rows(pymupdf.open(pdf))
    style, headers = layout.find_headers(rows, config.HEADER_STYLES, 1)
    return pdf, layout.render(rows, headers, config.HEADER_STYLES[style], config.HEADER_FORMAT,
                              config.LEGACY_SECTIONS, config.AREA_TAG)


def _q10_has_its_graph(text: str) -> bool:
    q10 = text.split("QUESTÃO 10 –")[1].split("QUESTÃO 11 –")[0]
    return "page_05_fig_007.png)" in q10.split("Com relação a esse gráfico")[0]


def test_figures_placed_after_their_text(tmp_path):
    # 2013 Q10: the graph sits under "Considere o gráﬁco ... →R a seguir." (was appended at the end)
    pdf, markdown = _markdown_2013()
    text, _ = insert_pdf_figures(pdf, markdown, tmp_path / "images", tmp_path, question=config.QUESTION_LINE)
    assert _q10_has_its_graph(text)


def test_figures_only_keeps_the_text(tmp_path):
    # Markdown extracted before the fix (every figure at the end), with a hand/LLM edit that must survive
    pdf, markdown = _markdown_2013()
    text, n = insert_pdf_figures(pdf, markdown, tmp_path / "images", tmp_path)
    links = FIGURE_LINK.findall(text)
    old = FIGURE_LINK.sub("", text).rstrip() + "\n\n" + "\n\n".join(links) + "\n"
    old = old.replace("Um determinado serviço", "Um determinado serviço (editado)")
    md = tmp_path / "caderno_2013.md"
    md.write_text(old, encoding="utf-8")
    replace_pdf_figures(md, pdf, tmp_path / "images", question=config.QUESTION_LINE)
    new = md.read_text(encoding="utf-8")
    assert _q10_has_its_graph(new) and len(FIGURE_LINK.findall(new)) == n
    assert FIGURE_LINK.sub("", new).split() == FIGURE_LINK.sub("", old).split()  # same text, figures moved

    md.write_text(old.replace(links[-1], ""), encoding="utf-8")  # a link removed by hand: left alone
    replace_pdf_figures(md, pdf, tmp_path / "images")
    assert md.read_text(encoding="utf-8") == old.replace(links[-1], "")


def test_a_damaged_header_is_pointed_out():
    # 2017: a hand edit turned "QUESTÃO 34 –" into "Execução 34 –"; the error says which line it is
    from ingest.core.split import split_questions
    from ingest.sources.poscomp.config import QUESTION_HEADER

    text = "QUESTÃO 1 – a\nA) 1\nExecução 2 – Arquivo direto\nA) 2\nQUESTÃO 3 – c\nA) 3"
    _, errors = split_questions(text, 3, QUESTION_HEADER)
    assert errors == ["question numbers are not 1..N in order (duplicates [], gaps [2])",
                      "Q2: this line looks like its header but doesn't match: 'Execução 2 – Arquivo direto'",
                      "found 2 questions, expected 3"]
