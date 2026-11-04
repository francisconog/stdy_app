"""Markdown + answer key -> exam JSON (see ingest/model.py), for sources whose extraction produces markdown
with one header line per question and lettered alternatives."""
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from ingest import model
from ingest.core.clean import clean, detect_noise
from ingest.core.split import parse_question, split_questions
from ingest.paths import read_json

PARSER_VERSION = 2
HEADING_TOLERANCE = 1  # a section heading may sit inside the first question of its section


class ParseError(RuntimeError):
    pass


@dataclass
class MarkdownExamConfig:
    question_header: re.Pattern  # group 1 = question number
    sections: dict[int, list[int]]  # exam section -> [first, last] question number
    n_questions: int
    noise_patterns: list[str] = field(default_factory=list)
    section_headings: dict[int, str] = field(default_factory=dict)  # section -> heading regex (removed, checked)


def load_answer_key(path: Path, wanted_label: str | None = None) -> tuple[dict[int, dict], dict[int, dict] | None, list[str]]:
    """Return ({number: answer entry}, answers_by_key or None, warnings) from an answer key JSON file.

    Several identical keys are merged; if they differ, the first is used and all are kept in answers_by_key."""
    keys = read_json(path)["keys"]
    if wanted_label:
        keys = [k for k in keys if str(wanted_label).casefold() in (k["label"] or "").casefold()]
        if not keys:
            raise ParseError(f"{path.name}: no key labelled {wanted_label!r}")
    keys = [k for k in keys if k["answers"]]
    if not keys:
        raise ParseError(f"{path.name} has no answers (scanned PDF? rerun extract with --llm)")

    as_tuples = [[(a["question"], a["answer"], a["annulled"]) for a in k["answers"]] for k in keys]
    by_number = {a["question"]: a for a in keys[0]["answers"]}
    if all(t == as_tuples[0] for t in as_tuples[1:]):
        return by_number, None, []
    by_key: dict[int, dict] = {}
    for k in keys:
        for a in k["answers"]:
            by_key.setdefault(a["question"], {})[k["label"] or f"key {keys.index(k) + 1}"] = a["answer"]
    differing = sorted(n for n, v in by_key.items() if len(set(v.values())) > 1)
    return by_number, by_key, [f"{len(keys)} answer keys differ on questions {differing}; "
                               f"'answer' uses {keys[0]['label']!r}, see answers_by_key"]


def section_of(number: int, sections: dict[int, list[int]]) -> int | None:
    return next((s for s, (lo, hi) in sections.items() if lo <= number <= hi), None)


def build_exam(*, exam: str, title: str, edition: str, markdown_path: Path, exam_dir: Path, media_dir: Path,
               answer_key: Path, answer_key_label: str | None, cfg: MarkdownExamConfig, rights: dict,
               markdown: str | None = None, groups: dict[int, str] | None = None) -> dict:
    """`markdown` overrides the file's text (a source may preprocess it); `groups` maps question numbers to
    the id of the shared passage they belong to."""
    markdown = markdown if markdown is not None else markdown_path.read_text(encoding="utf-8")
    cleaned = clean(markdown, cfg.noise_patterns, cfg.section_headings)
    raws, errors = split_questions(cleaned.text, cfg.n_questions, cfg.question_header)
    if not raws:
        raise ParseError(f"no question headers found in {markdown_path.name} "
                         "(different format? set question_pattern in exam.yaml)")
    exam_warnings = [f"error: {e}" for e in errors]
    exam_warnings += [f"noise candidate on {n} pages: {line!r}" for line, n in detect_noise(
        markdown, cfg.noise_patterns + list(cfg.section_headings.values()), cfg.question_header)]

    # section headings should sit at their section's first question (sanity check for the ranges)
    starts = [(r.line, r.number) for r in raws]
    for section, line in cleaned.headings:
        at = max((n for l, n in starts if l <= line), default=0)
        if section in cfg.sections and abs(at - (cfg.sections[section][0] - 1)) > HEADING_TOLERANCE:
            exam_warnings.append(f"heading of section {section} found after Q{at}, "
                                 f"but the section starts at Q{cfg.sections[section][0]}")

    answers, answers_by_key, key_warnings = load_answer_key(answer_key, answer_key_label)
    exam_warnings += key_warnings

    questions = []
    for raw in raws:
        q = parse_question(raw, f"{exam}-{edition}-{raw.number:02d}", edition, markdown_path.parent, media_dir)
        key = answers.get(raw.number)
        if key is None:
            q["warnings"].append("not in the answer key")
        q.update({
            "exam_section": section_of(raw.number, cfg.sections),
            "answer": key and key["answer"],
            "annulled": bool(key and key["annulled"]),
            "source_field": key and (key.get("field") or key.get("area")),
            "group": (groups or {}).get(raw.number),
        })
        if key and key.get("stats"):
            q["stats"] = key["stats"]
        if answers_by_key:
            q["answers_by_key"] = answers_by_key.get(raw.number, {})
        questions.append(q)

    counts = Counter(len(q["alternatives"]) for q in questions if q["alternatives"])
    n_alternatives = counts.most_common(1)[0][0] if counts else 0
    for q in questions:
        if q["alternatives"] and len(q["alternatives"]) != n_alternatives:
            q["warnings"].append(f"{len(q['alternatives'])} alternatives; most questions have {n_alternatives}")

    return {
        "exam": {
            "exam": exam,
            "title": title,
            "edition": edition,
            "year": model.edition_year(edition),
            "rights": rights,
            "source": markdown_path.relative_to(exam_dir).as_posix(),
            "n_questions": len(questions),
            "n_alternatives": n_alternatives,
            "sections": {str(s): r for s, r in cfg.sections.items()},
            "parser_version": PARSER_VERSION,
            "warnings": exam_warnings,
        },
        "questions": [model.question(**q) for q in questions],
    }
