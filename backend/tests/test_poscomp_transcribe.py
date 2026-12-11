"""POSCOMP booklets transcribed page by page (`extract --llm`), with a stub model: no API calls."""
import shutil

import pymupdf
import pytest

from ingest import sources
from ingest.core import llm
from ingest.core.figures import box_marker, crop_figure_boxes, pixmap, raster_rects
from ingest.core.text import strip_fences
from ingest.sources.base import ExtractOptions
from ingest.sources.poscomp import config, transcribe
from tests.local_data import needs_data, require_data

POSCOMP = sources.get("poscomp")
PATHS = POSCOMP.paths()
LLM = ExtractOptions(answers=False, llm=True, model="stub", api_key="k")


def copy_edition(tmp_path, year: str, *patterns: str):
    require_data(f"exams/poscomp/raw/{year}")
    raw = POSCOMP.paths(tmp_path).raw(year)
    raw.mkdir(parents=True)
    for pattern in patterns:
        for f in PATHS.raw(year).glob(pattern):
            shutil.copy(f, raw)
    return POSCOMP.paths(tmp_path), raw


INVENTED = "QUESTÃO 27 – Considere a árvore binária de busca abaixo e as afirmações sobre ela.\nA) 1\nB) 2\nC) 3\nD) 4\nE) 5"


def stub_model(monkeypatch, pdf, legacy: bool, invent: dict[int, int] | None = None, extra: dict[int, str] | None = None,
               empty: dict[int, int] | None = None):
    """A model that transcribes each page faithfully: its question numbers (stem "$x^2$", choices 1-5) and the
    page's words. On a page p of `invent` its first invent[p] replies are an invented question instead, of `empty`
    no reply at all (the output budget ran out). Returns the pages it was called for, in order."""
    doc = pymupdf.open(pdf)
    numbers = transcribe.page_numbers(doc, legacy)
    by_image = {pixmap(doc[p]).tobytes("png"): p for p in transcribe.question_pages(doc, legacy)}
    calls = []

    def vision(model, key, prompt, images):
        p = by_image[images[0]]
        calls.append(p)
        if calls.count(p) <= (empty or {}).get(p, 0):
            raise llm.LLMError("empty reply (finish_reason='length', 16384 output tokens)", cost=0.01)
        if calls.count(p) <= (invent or {}).get(p, 0):
            return llm.Reply(INVENTED)
        words = "\n".join(f"- {line}" for line in doc[p].get_text().splitlines() if line.strip())
        questions = "\n\n".join(f"QUESTÃO {n} – $x^2$\nA) 1\nB) 2\nC) 3\nD) 4\nE) 5" for n in numbers.get(p, []))
        return llm.Reply(f"{words}\n\n{questions}{(extra or {}).get(p, '')}", cost=0.001)

    monkeypatch.setattr(llm, "vision", vision)
    return calls


def test_transcribed_booklet_extracts_and_parses(tmp_path, monkeypatch):
    paths, raw = copy_edition(tmp_path, "2013", "caderno_2013.pdf", "gabarito_2013.json")
    pdf = raw / "caderno_2013.pdf"
    # page 5 holds Q10's graph: a rough box around it is cropped to the embedded image exactly
    graph = raster_rects(pymupdf.open(pdf)[4])[0]
    calls = stub_model(monkeypatch, pdf, legacy=True, extra={4: "\n\n[FIGURE: 370, 470, 670, 615]"})
    POSCOMP.extract("2013", paths, LLM)

    pages = transcribe.question_pages(pymupdf.open(pdf), legacy=True)
    assert calls == pages and all(transcribe.page_file(pdf, p).is_file() for p in pages)
    exam = POSCOMP.parse("2013", paths, media_dir=tmp_path / "media")
    assert exam["exam"]["n_questions"] == 70 and not exam["exam"]["warnings"]
    assert [q["number"] for q in exam["questions"]] == list(range(1, 71))
    [figure] = [f for q in exam["questions"] for f in q["figures"]]
    assert pymupdf.Pixmap(tmp_path / "media" / figure["path"].split("/")[-1]).width == pytest.approx(graph.width * 200 / 72, abs=2)

    # later runs re-assemble the stored pages for free, hand corrections included
    monkeypatch.setattr(llm, "vision", lambda *a: pytest.fail("no model call expected"))
    page = transcribe.page_file(pdf, pages[0])
    page.write_text(page.read_text(encoding="utf-8").replace("QUESTÃO 1 – $x^2$", "QUESTÃO 1 – $x^3$"), encoding="utf-8")
    POSCOMP.extract("2013", paths, ExtractOptions(answers=False))
    assert "QUESTÃO 01 – $x^3$" in (raw / "caderno_2013.md").read_text(encoding="utf-8")

    # a figure fixed by hand in fixed_figures/ replaces the extracted one, and survives the next extract
    name = figure["path"].split("/")[-1]
    (raw / "fixed_figures").mkdir()
    pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 10, 10), False).save(raw / "fixed_figures" / name)
    POSCOMP.parse("2013", paths, media_dir=tmp_path / "media")
    assert (tmp_path / "media" / name).read_bytes() == (raw / "fixed_figures" / name).read_bytes()


def test_invented_pages_are_retried_or_rejected(tmp_path, monkeypatch, capsys):
    paths, raw = copy_edition(tmp_path, "2013", "caderno_2013.pdf", "gabarito_2013.json")
    pdf, md = raw / "caderno_2013.pdf", raw / "caderno_2013.md"
    md.write_text("the text-layer extraction\n", encoding="utf-8")
    # page 9 (Q21-22) is invented once, then right; page 19 (Q50) is invented twice
    calls = stub_model(monkeypatch, pdf, legacy=True, invent={8: 1, 18: 2})
    POSCOMP.extract("2013", paths, LLM)
    assert calls.count(8) == 2 and calls.count(18) == 2
    assert "QUESTÃO 21" in transcribe.page_file(pdf, 8).read_text(encoding="utf-8")
    assert not transcribe.page_file(pdf, 18).exists()
    assert transcribe.page_file(pdf, 18, ".rejected.md").read_text(encoding="utf-8") == INVENTED
    err = capsys.readouterr().err
    assert "p19: transcription failed twice (questions [27] instead of [50]; only" in err
    assert md.read_text(encoding="utf-8") == "the text-layer extraction\n"  # not replaced while a page is missing

    # the next run pays only for page 19; a stored page that fails the check is set aside and redone
    transcribe.page_file(pdf, 21).write_text(INVENTED, encoding="utf-8")
    calls = stub_model(monkeypatch, pdf, legacy=True)
    POSCOMP.extract("2013", paths, LLM)
    assert calls == [18, 21] and transcribe.page_file(pdf, 21, ".rejected.md").is_file()
    exam = POSCOMP.parse("2013", paths, media_dir=tmp_path / "media")
    assert [q["number"] for q in exam["questions"]] == list(range(1, 71)) and not exam["exam"]["warnings"]


def test_a_page_without_reply_is_retried_then_skipped(tmp_path, monkeypatch, capsys):
    # 2011 p18: the model spent its whole output budget and replied nothing; the other pages go on
    paths, raw = copy_edition(tmp_path, "2013", "caderno_2013.pdf", "gabarito_2013.json")
    pdf = raw / "caderno_2013.pdf"
    calls = stub_model(monkeypatch, pdf, legacy=True, empty={8: 1, 18: 2})
    POSCOMP.extract("2013", paths, LLM)
    assert calls.count(8) == 2 and calls.count(18) == 2
    assert transcribe.page_file(pdf, 8).is_file() and not transcribe.page_file(pdf, 18).exists()
    assert not transcribe.page_file(pdf, 18, ".rejected.md").exists()
    assert transcribe.page_file(pdf, 21).is_file() and not (raw / "caderno_2013.md").exists()
    err = capsys.readouterr().err
    assert "p19: transcription failed twice (no reply: empty reply (finish_reason='length'" in err

    calls = stub_model(monkeypatch, pdf, legacy=True)  # the next run pays only for that page
    POSCOMP.extract("2013", paths, LLM)
    assert calls == [18] and (raw / "caderno_2013.md").is_file()


@needs_data("exams/poscomp/raw/2013")
def test_check_against_the_text_layer():
    page = pymupdf.open(PATHS.raw("2013") / "caderno_2013.pdf")[8]  # Q21-22
    layer = page.get_text()
    faithful = "QUESTÃO 21 – " + layer.replace("\n21\n", "\n").replace("\n22\n", "\nQUESTÃO 22 – ")
    assert transcribe.check(faithful, layer, [21, 22]) == []
    assert transcribe.check(INVENTED, layer, [21, 22])[0] == "questions [27] instead of [21, 22]"
    assert transcribe.check(config.NO_QUESTIONS, layer, [21, 22]) == ["questions none instead of [21, 22]"]
    assert transcribe.check(config.NO_QUESTIONS, "", []) == []  # a blank page


def test_only_the_parsed_booklet_is_transcribed(tmp_path, monkeypatch):
    # 2017 has two versions of the exam; exam.yaml says to parse tipo 1, so tipo 2 keeps its text-layer markdown
    paths, raw = copy_edition(tmp_path, "2017", "caderno_2017_tipo*.pdf", "caderno_2017_tipo2.md", "exam.yaml")
    tipo1 = raw / "caderno_2017_tipo1.pdf"
    tipo2 = (raw / "caderno_2017_tipo2.md").read_text(encoding="utf-8")
    calls = stub_model(monkeypatch, tipo1, legacy=False)
    POSCOMP.extract("2017", paths, LLM)
    assert calls == transcribe.question_pages(pymupdf.open(tipo1), legacy=False)
    assert not transcribe.transcripts(raw / "caderno_2017_tipo2.pdf").exists()
    assert (raw / "caderno_2017_tipo2.md").read_text(encoding="utf-8") == tipo2
    assert "QUESTÃO 70 – $x^2$" in (raw / "caderno_2017_tipo1.md").read_text(encoding="utf-8")


def test_headers_normalized():
    for header in ["**Questão 7.**", "QUESTÃO 07 -", "Questao 7 –", "**QUESTÃO 7** –"]:
        assert transcribe.HEADER.sub(lambda m: f"QUESTÃO {int(m[1]):02d} – ", f"{header} Texto") == "QUESTÃO 07 – Texto"


def test_fences_only_stripped_around_the_whole_reply():
    assert strip_fences("```markdown\nQUESTÃO 1 – x\n```") == "QUESTÃO 1 – x"
    code_at_end = "QUESTÃO 1 – Considere:\n```\nx = 1\n```"
    assert strip_fences(code_at_end) == code_at_end


@needs_data("exams/poscomp/raw/2013")
def test_figure_box_snaps_to_embedded_image(tmp_path):
    page = pymupdf.open(PATHS.raw("2013") / "caderno_2013.pdf")[4]
    graph = raster_rects(page)[0]
    w, h = page.rect.width, page.rect.height
    near = f"[FIGURE: {graph.x0 / w * 1000 + 15:.0f}, {graph.y0 / h * 1000 - 10:.0f}, " \
           f"{graph.x1 / w * 1000:.0f}, {graph.y1 / h * 1000 + 10:.0f}]"
    far = "[FIGURE: 100, 100, 300, 200]"  # somewhere else: cropped as given (with a margin)
    text, n = crop_figure_boxes(f"{near}\n{far}", page, tmp_path, tmp_path, snap=raster_rects(page))
    snapped, kept = (pymupdf.Pixmap(tmp_path / f"page_05_fig_0{i}.png") for i in (1, 2))
    assert n == 2 and snapped.width == pytest.approx(graph.width * 200 / 72, abs=2)
    assert kept.width == pytest.approx((0.2 + 0.04) * w * 200 / 72, abs=2)


@needs_data("exams/poscomp/raw/2013")
def test_pictured_choices_go_to_their_letters(tmp_path, capsys):
    # 2013 Q7: five graphs labelled a)-e) in a grid; the model boxed three, under the wrong letters
    page = pymupdf.open(PATHS.raw("2013") / "caderno_2013.pdf")[3]
    reply = ("QUESTÃO 7 – Assinale o esboço do gráfico.\nA) \nB) \n[FIGURE: 420, 704, 617, 772]\nC) \n"
             "[FIGURE: 691, 707, 884, 780]\nD) \nE) \n[FIGURE: 423, 794, 616, 868]")
    images = transcribe.choice_images(page)
    assert sorted(images) == list("ABCDE") and images["A"].x0 < images["B"].x0 < images["C"].x0
    text = transcribe.place_choice_images(reply, page)
    assert text.splitlines()[0] == "QUESTÃO 7 – Assinale o esboço do gráfico."
    choices = text.splitlines()[1:]
    assert [c[:3] for c in choices] == ["A) ", "B) ", "C) ", "D) ", "E) "] and all("[FIGURE:" in c for c in choices)
    assert transcribe.unboxed_images(text, page) == []
    md, n = crop_figure_boxes(text, page, tmp_path, tmp_path, snap=raster_rects(page))
    assert n == 5 and md.splitlines()[1].startswith("A) ![Figure 1 (page 4)]")
    assert pymupdf.Pixmap(tmp_path / "page_04_fig_01.png").width == pytest.approx(images["A"].width * 200 / 72, abs=2)
    # A and D sit under an empty clipping path: MuPDF draws nothing there, so they're drawn again
    assert not any(pymupdf.Pixmap(tmp_path / f"page_04_fig_0{i}.png").is_unicolor for i in range(1, 6))

    # choices with text are left alone: the pictures belong to something else
    assert transcribe.place_choice_images("QUESTÃO 7 – x\nA) 1\nB) 2\nC) 3\nD) 4\nE) 5", page).endswith("E) 5")


@needs_data("exams/poscomp/raw/2013")
def test_picture_boxed_twice_is_cropped_once_and_missing_ones_reported(tmp_path):
    # 2013 page 17: four circuits; the model split one in two boxes and missed another
    page = pymupdf.open(PATHS.raw("2013") / "caderno_2013.pdf")[16]
    reply = ("QUESTÃO 44 – Circuitos:\n[FIGURE: 182, 135, 500, 223]\n[FIGURE: 594, 247, 864, 291]\n"
             "[FIGURE: 188, 268, 500, 339]\n[FIGURE: 594, 291, 864, 335]")
    [missing] = transcribe.unboxed_images(reply, page)
    assert box_marker(missing, page) == "[FIGURE: 565, 135, 893, 237]"
    md, n = crop_figure_boxes(reply, page, tmp_path, tmp_path, snap=raster_rects(page))
    assert n == 3 and md.count("![") == 3


@needs_data("exams/poscomp/raw/2013", "exams/poscomp/raw/2014")
def test_pictures_under_an_empty_clip_are_drawn():
    # MuPDF renders 2013 Q7's choices A and D and a 2014 code listing as blank: crops and the page image the
    # model sees must show them
    for year, page_index in [("2013", 3), ("2014", 9)]:
        page = pymupdf.open(PATHS.raw(year) / f"caderno_{year}.pdf")[page_index]
        hidden = [r for r in raster_rects(page) if page.get_pixmap(clip=r, dpi=36).is_unicolor]
        assert hidden and all(not pixmap(page, r).is_unicolor for r in hidden)
        assert pixmap(page).samples != page.get_pixmap(dpi=200).samples
    page = pymupdf.open(PATHS.raw("2013") / "caderno_2013.pdf")[4]  # nothing hidden: the plain render
    assert pixmap(page).samples == page.get_pixmap(dpi=200).samples
