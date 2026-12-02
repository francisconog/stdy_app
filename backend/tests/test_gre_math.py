"""GRE Mathematics source: answer keys, page selection and transcription assembly (no API calls)."""
import pymupdf
import pytest

from ingest import sources
from ingest.core import answer_keys, llm
from ingest.core.figures import crop_figure_boxes
from ingest.sources.base import ExtractOptions
from ingest.sources.gre_math import normalize_transcription, parse_answer_key, question_pages
from tests.local_data import needs_data

GRE = sources.get("gre_math")
PATHS = GRE.paths()
FORMS = ["GR0568", "GR1268", "GR9768"]
needs_pdfs = needs_data(*(f"gre_math/raw/{form}" for form in FORMS))  # the practice books are copyrighted


@needs_pdfs
@pytest.mark.parametrize("form", FORMS)
def test_answer_keys_have_66_answers_with_p_correct(form):
    rows = answer_keys.page_rows(pymupdf.open(PATHS.raw(form) / f"Answer_Key_{form}.pdf")[0])
    [key] = parse_answer_key(rows, form)
    assert [a["question"] for a in key["answers"]] == list(range(1, 67))
    assert all(a["answer"] in "ABCDE" and 0 < a["stats"]["p_correct"] <= 100 for a in key["answers"])
    assert not answer_keys.check([key])


@needs_pdfs
def test_known_answers():
    rows = answer_keys.page_rows(pymupdf.open(PATHS.raw("GR0568") / "Answer_Key_GR0568.pdf")[0])
    answers = {a["question"]: a for a in parse_answer_key(rows, "GR0568")[0]["answers"]}
    assert (answers[1]["answer"], answers[1]["stats"]["p_correct"]) == ("B", 84)
    assert (answers[36]["answer"], answers[36]["stats"]["p_correct"]) == ("A", 47)


@needs_pdfs
@pytest.mark.parametrize("form, n_pages", [("GR0568", 27), ("GR1268", 27), ("GR9768", 22)])
def test_question_pages_skip_scratch_work(form, n_pages):
    doc = pymupdf.open(PATHS.raw(form) / f"Practice_{form}.pdf")
    pages = question_pages(doc)
    assert len(pages) == n_pages and all(p % 2 == 0 for p in pages)  # odd pages (1-based); even ones are scratch
    assert question_pages(doc, "1-5") == [0, 1, 2, 3, 4]


def test_normalize_transcription():
    text = "```markdown\nQUESTION 1 – $\\int_0^1 x\\,dx =$\n(A) 0 (B) $\\frac12$ (C) 1 (D) 2 (E) 3\n```"
    assert normalize_transcription(text).split("\n") == [
        "QUESTION 1 – $\\int_0^1 x\\,dx =$", "A) 0", "B) $\\frac12$", "C) 1", "D) 2", "E) 3"]
    assert normalize_transcription("QUESTION 2 – Let\n    f(x) = 1\n(A) a") == "QUESTION 2 – Let\n    f(x) = 1\nA) a"


@needs_pdfs
def test_figure_boxes_cropped_and_bad_boxes_fall_back(tmp_path):
    page = pymupdf.open(PATHS.raw("GR9768") / "Practice_GR9768.pdf")[2]
    text, n = crop_figure_boxes("a\n[FIGURE: 300, 330, 700, 620]\nb\n[FIGURE: 5, 5, 6, 6]", page, tmp_path, tmp_path)
    assert n == 2 and "![Figure 1 (page 3)](page_03_fig_01.png)" in text
    assert "figure box unusable" in text  # a degenerate box keeps the whole page instead
    assert pymupdf.open(tmp_path / "page_03_fig_01.png")[0].rect.width < pymupdf.open(tmp_path / "page_03_fig_02.png")[0].rect.width


@needs_pdfs
def test_extract_and_parse_with_stub_model(tmp_path, monkeypatch):
    import shutil

    shutil.copytree(PATHS.raw("GR9768"), tmp_path / "gre_math" / "raw" / "GR9768")
    numbers = iter(range(1, 67))

    def vision(model, key, prompt, images):
        qs = [n for n in (next(numbers, None) for _ in range(3)) if n]
        return llm.Reply("\n\n".join(f"QUESTION {n} – Statement {n}.\n(A) 1 (B) 2 (C) 3 (D) 4 (E) 5" for n in qs))

    monkeypatch.setattr(llm, "vision", vision)
    paths = GRE.paths(tmp_path)
    GRE.extract("GR9768", paths, ExtractOptions(llm=True, model="stub", api_key="k"))
    exam = GRE.parse("GR9768", paths, media_dir=tmp_path / "media")
    assert exam["exam"]["n_questions"] == 66 and not exam["exam"]["warnings"]
    q = exam["questions"][0]
    assert (q["uid"], q["answer"], q["stats"], len(q["alternatives"])) == ("gre_math-GR9768-01", "C", {"p_correct": 73}, 5)
    assert exam["exam"]["rights"]["status"] == "restricted"


@needs_pdfs
def test_a_page_without_reply_is_retried_then_skipped(tmp_path, monkeypatch, capsys):
    import shutil

    shutil.copytree(PATHS.raw("GR9768"), tmp_path / "gre_math" / "raw" / "GR9768",
                    ignore=shutil.ignore_patterns("transcripts", "*.md"))
    calls = []

    def vision(model, key, prompt, images):  # the second page never gets a reply, the third only on retry
        calls.append(images[0])
        page = list(dict.fromkeys(calls)).index(images[0])
        if page == 1 or (page == 2 and calls.count(images[0]) == 1):
            raise llm.LLMError("empty reply (finish_reason='length')")
        return llm.Reply("QUESTION 1 – x\n(A) 1 (B) 2 (C) 3 (D) 4 (E) 5")

    monkeypatch.setattr(llm, "vision", vision)
    paths = GRE.paths(tmp_path)
    GRE.extract("GR9768", paths, ExtractOptions(llm=True, model="stub", api_key="k"))
    raw = paths.raw("GR9768")
    transcripts = sorted(f.name for f in (raw / "transcripts").glob("page_*.md"))
    n_pages = len(set(calls))
    assert len(calls) == n_pages + 2 and len(transcripts) == n_pages - 1
    assert "no reply twice" in capsys.readouterr().err and not list(raw.glob("*.md"))


def test_choice_markers_inside_latex_are_not_split():
    line = r"(B) $\{(a,\ 1 - 2a,\ c) \mid a, c \text{ real}\}$"
    assert normalize_transcription(line) == r"B) $\{(a,\ 1 - 2a,\ c) \mid a, c \text{ real}\}$"
    assert normalize_transcription("(A) $x$ (B) $y$") == "A) $x$\nB) $y$"


def test_shared_passage_moves_to_each_question():
    from ingest.sources.gre_math import attach_shared_passages

    md = ("QUESTION 27 – Q27?\nA) a\nE) e\n\nQuestions 28–29 are based on the following information.\n\n"
          "Let $S$ be a semicircle.\n\nQUESTION 28 – Area?\nA) 1\n\nQUESTION 29 – Length?\nA) 2\n\nQUESTION 30 – Q30?\nA) 3")
    out, groups = attach_shared_passages(md, "GR8767")
    assert groups == {28: "GR8767-q28-29", 29: "GR8767-q28-29"}
    assert "E) e\n\nQUESTION 28" in out  # removed from Q27's last choice
    assert "QUESTION 28 – Let $S$ be a semicircle.\n\nArea?" in out
    assert "QUESTION 29 – Let $S$ be a semicircle.\n\nLength?" in out
    assert "QUESTION 30 – Q30?" in out
