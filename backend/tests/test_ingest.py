"""Pipeline tests with POSCOMP 2026 as fixture (data/exams/poscomp/raw/2026)."""
import json

import pytest

from ingest import sources
from ingest.core.label import Context, LabelError, build_label, parse_reply
from ingest.core.taxonomy import load_taxonomy
from tests.local_data import require_data

POSCOMP = sources.get("poscomp")
PATHS = POSCOMP.paths()


@pytest.fixture(scope="module")
def tax():
    return load_taxonomy(PATHS.taxonomy)


@pytest.fixture(scope="module")
def exam(tmp_path_factory):
    require_data("exams/poscomp/raw/2026")
    # figures are copied to a temporary media folder, not data/media
    return POSCOMP.parse("2026", PATHS, media_dir=tmp_path_factory.mktemp("media"))


@pytest.fixture(scope="module")
def ctx(tax):
    return Context(POSCOMP, PATHS, tax)


@pytest.fixture(scope="module")
def questions(exam):
    return {q["number"]: q for q in exam["questions"]}


def test_split_finds_70_questions_in_order(exam):
    assert [q["number"] for q in exam["questions"]] == list(range(1, 71))
    assert not [w for w in exam["exam"]["warnings"] if w.startswith("error")]


def test_every_question_has_4_alternatives(exam):
    assert exam["exam"]["n_alternatives"] == 4
    assert all([a["letter"] for a in q["alternatives"]] == list("ABCD") for q in exam["questions"])


def test_q21_heading_removed_and_pseudocode_kept(questions):
    stem = questions[21]["stem"]
    assert "FUNDAMENTOS DA COMPUTAÇÃO" not in stem
    assert "ALGO(A, n):\n  se n ≤ 1: retorne" in stem
    assert "PROCESSA(A, n)" in stem


def test_page_furniture_removed(exam):
    text = json.dumps(exam, ensure_ascii=False)
    for noise in ("1091_POSCOMP_NS_DM", "Execução: Fundatec", "EXAME POSCOMP 2026", "17:29:30"):
        assert noise not in text


def test_five_figures_detected(questions):
    counts = {n: len(q["figures"]) for n, q in questions.items() if q["figures"]}
    assert counts == {31: 1, 42: 2, 56: 1, 59: 1}
    assert all(f["path"].startswith("media/2026/") for q in questions.values() for f in q["figures"])


def test_annulled_and_identical_keys(exam, questions):
    assert [n for n, q in questions.items() if q["annulled"]] == [9, 25]
    assert questions[9]["answer"] is None
    assert "answers_by_key" not in questions[1]  # both 2026 keys are identical
    assert not [w for w in exam["exam"]["warnings"] if "answer keys differ" in w]


def test_sections_by_number_range(questions):
    assert (questions[20]["exam_section"], questions[21]["exam_section"], questions[51]["exam_section"]) == (1, 2, 3)


def test_label_validation_rejects_unknown_subject(tax):
    with pytest.raises(LabelError, match="not a subject id"):
        parse_reply('{"subject": "mat.nope", "secondary_subjects": [], "confidence": "high"}', tax)
    with pytest.raises(LabelError, match="secondary"):
        parse_reply('{"subject": "mat.comb.contagem", "secondary_subjects": ["x.y"], "confidence": "high"}', tax)


def test_label_derives_course_and_field(ctx, tax, questions):
    reply = '```json\n{"subject": "fund.cd.numeracao", "secondary_subjects": ["fund.cd.numeracao"], ' \
            '"confidence": "high", "rationale": "binary to decimal", "gap": null}\n```'
    label = build_label(ctx, questions[17], "2026", parse_reply(reply, tax), None, "model:test", vision=False)
    assert (label["field"], label["course"], label["subject"]) == ("fund", "fund.cd", "fund.cd.numeracao")
    assert label["secondary_subjects"] == []  # the primary is never repeated as secondary
    assert label["exam_section"] == 1  # the question keeps its own section
    assert label["exam"] == 2026


def test_figures_cap_confidence_without_vision(ctx, tax, questions):
    parsed = parse_reply('{"subject": "fund.cd.combinacionais", "confidence": "high"}', tax)
    assert build_label(ctx, questions[31], "2026", parsed, None, "model:t", vision=False)["confidence"] == "medium"
    assert build_label(ctx, questions[31], "2026", parsed, None, "model:t", vision=True)["confidence"] == "high"


def test_source_field_disagreement_lowers_confidence(ctx, tax, questions):
    q = dict(questions[17], source_field="Matemática")
    label = build_label(ctx, q, "2026", parse_reply('{"subject": "fund.cd.numeracao", "confidence": "high"}', tax),
                        None, "model:t", vision=False)
    assert label["confidence"] == "low" and "answer key area" in label["note"]


def test_question_schema(questions):
    q = questions[1]
    assert q["uid"] == "poscomp-2026-01"
    assert (q["kind"], q["group"], q["items"]) == ("single_choice", None, [])


def test_prompt_mentions_exam_and_examples(tax):
    from ingest.core.label import system_prompt

    prompt = system_prompt(POSCOMP)
    assert prompt.startswith("You label questions from POSCOMP")
    assert "fund.cd.numeracao" in prompt and "microservices" in prompt


def test_labeler_retries_once_then_uses_cache(tax, questions, tmp_path, monkeypatch):
    from ingest.core import llm
    from ingest.core.label import Labeler

    replies = iter(['{"subject": "mat.unknown", "confidence": "high"}',  # invalid -> retry with the error
                    '{"subject": "mat.comb.contagem", "secondary_subjects": [], "confidence": "high"}'])
    sent = []

    def chat(model, messages, key):
        sent.append([dict(m) for m in messages])
        return llm.Reply(next(replies), prompt_tokens=10, completion_tokens=5)

    monkeypatch.setattr(llm, "chat", chat)  # no API key or network
    labeler = Labeler(Context(POSCOMP, POSCOMP.paths(tmp_path), tax), "test/model", key="k")

    label = labeler.label(questions[6], "2026")
    assert label["subject"] == "mat.comb.contagem" and label["labeled_by"] == "model:test/model"
    assert len(sent) == 2 and "invalid" in sent[1][-1]["content"]
    assert labeler.label(questions[6], "2026")["subject"] == "mat.comb.contagem"  # served from the cache
    assert (labeler.usage.calls, labeler.usage.cached) == (2, 1)


def test_an_empty_reply_is_an_error_that_keeps_its_cost(monkeypatch):
    # a reply cut off by its output budget is billed: the retry loops (extract --llm) add the error's cost
    import io
    import urllib.request

    from ingest.core import llm

    body = {"choices": [{"message": {"content": ""}, "finish_reason": "length"}],
            "usage": {"prompt_tokens": 900, "completion_tokens": 16384, "cost": 0.012}}
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout: io.BytesIO(json.dumps(body).encode()))
    with pytest.raises(llm.LLMError, match=r"finish_reason='length', 16384 output tokens") as error:
        llm.chat("test/model", [], "k")  # no network: urlopen is the stub above
    assert error.value.cost == 0.012
    assert llm.LLMError("HTTP 500").cost == 0


def test_rights_recorded_and_overridable(exam, tmp_path):
    from ingest.sources.base import Rights

    assert exam["exam"]["rights"]["status"] == "unknown"
    assert exam["exam"]["rights"]["holder"].startswith("Sociedade Brasileira")
    assert sources.get("gre_math").rights.status == "restricted"

    # exam.yaml can override per edition
    paths = POSCOMP.paths(tmp_path)
    paths.raw("2026").mkdir(parents=True)
    (paths.raw("2026") / "exam.yaml").write_text("rights: {status: redistributable, basis: confirmed by SBC}\n")
    rights = POSCOMP.rights_for("2026", paths)
    assert (rights["status"], rights["basis"], rights["holder"]) == (
        "redistributable", "confirmed by SBC", POSCOMP.rights.holder)

    with pytest.raises(ValueError, match="unknown rights status"):
        Rights(status="public", holder="x", basis="y")
