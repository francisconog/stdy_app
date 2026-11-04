"""Label questions with one taxonomy subject via an LLM, with validation, retry, cache and human overrides."""
import hashlib
import json
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from ingest.core import llm
from ingest.core.split import FIGURE
from ingest.core.taxonomy import Taxonomy
from ingest.paths import Paths, read_json, write_json
from ingest.sources.base import ExamSource

PROMPT_VERSION = 2  # 2: shared bilingual taxonomy listing (names + syllabus phrases per exam)
CONFIDENCE = ("high", "medium", "low")
MAX_SECONDARY = 2
RESPONSE_SHAPE = ('{"subject": "<subject id>", "secondary_subjects": ["<subject id>"], "confidence": "high", '
                  '"rationale": "<one short sentence>", "gap": null}')


class LabelError(ValueError):
    pass


@dataclass
class Context:
    source: ExamSource
    paths: Paths
    tax: Taxonomy


def rules(source: ExamSource) -> list[str]:
    ctx = source.labeling
    scenario = f" {ctx.scenario_example}" if ctx.scenario_example else ""
    section = f" ({ctx.section_example})" if ctx.section_example else ""
    return [
        "Choose the single subject that best matches what the question tests, not the scenario it is wrapped in."
        + scenario,
        "Pick the subject from the whole taxonomy. The exam section is only a hint: questions sometimes sit in a "
        f"section that differs from their syllabus course{section}.",
        "Add up to 2 secondary subjects only when the question genuinely needs them to be solved. Otherwise use [].",
        'Report confidence as "high", "medium" or "low".',
        'If no subject fits, still choose the closest one, set confidence "low", and describe the missing topic in '
        '"gap". Otherwise "gap" is null.',
    ]


def system_prompt(source: ExamSource) -> str:
    numbered = "\n".join(f"{i}. {r}" for i, r in enumerate(rules(source), 1))
    return (f"You label questions from {source.labeling.description}, with subjects from a fixed taxonomy.\n\n"
            f"Rules:\n{numbered}\n{len(rules(source)) + 1}. Answer with JSON only, in exactly this shape:\n"
            f"{RESPONSE_SHAPE}")


def taxonomy_block(tax: Taxonomy) -> str:
    return ("Taxonomy, one subject per line (id | course | subject (other names) | official syllabus phrases per "
            "exam):\n" + tax.prompt_listing())


def _format_answer(q: dict) -> str:
    if q["annulled"]:
        return "none (question annulled)"
    answer = q["answer"]
    if answer is None:
        return "unknown"
    return ", ".join(map(str, answer)) if isinstance(answer, list) else str(answer)


def question_block(q: dict, edition: str, source: ExamSource, vision: bool) -> str:
    counter = iter(range(1, 100))
    placeholder = (lambda m: f"[figure {next(counter)} attached]") if vision else (lambda m: "[figure omitted]")
    section = q.get("exam_section")
    parts = [f"Exam: {source.title} {edition}, question {q['number']}, section {section} "
             f"({source.labeling.section_names.get(section, 'unknown')})",
             f"Statement:\n{FIGURE.sub(placeholder, q['stem'])}"]
    if q.get("alternatives"):
        parts.append("Alternatives:\n" + "\n".join(f"{a['letter']}) {FIGURE.sub(placeholder, a['text'])}"
                                                   for a in q["alternatives"]))
    if q.get("items"):
        parts.append("Items (true/false):\n" + "\n".join(f"({i['label']}) {FIGURE.sub(placeholder, i['text'])}"
                                                        for i in q["items"]))
    parts.append(f"Correct answer: {_format_answer(q)}")
    return "\n\n".join(parts)


def parse_reply(text: str | None, tax: Taxonomy) -> dict:
    """Validate a model reply; raise LabelError with a message that can be sent back to the model."""
    if not text or not text.strip():
        raise LabelError("the reply was empty")
    body = re.sub(r"^```\w*\s*|\s*```$", "", text.strip())
    start, end = body.find("{"), body.rfind("}")
    try:
        data = json.loads(body[start:end + 1]) if start != -1 else None
    except json.JSONDecodeError as e:
        raise LabelError(f"the reply is not valid JSON ({e})")
    if not isinstance(data, dict):
        raise LabelError("the reply must be a single JSON object")
    subject = data.get("subject")
    if subject not in tax.subjects:
        raise LabelError(f"subject {subject!r} is not a subject id from the taxonomy")
    secondary = data.get("secondary_subjects") or []
    if not isinstance(secondary, list):
        raise LabelError("secondary_subjects must be a list")
    unknown = [s for s in secondary if s not in tax.subjects]
    if unknown:
        raise LabelError(f"secondary subject(s) {unknown} are not subject ids from the taxonomy")
    confidence = str(data.get("confidence", "")).lower()
    if confidence not in CONFIDENCE:
        raise LabelError(f"confidence must be one of {CONFIDENCE}, got {data.get('confidence')!r}")
    secondary = list(dict.fromkeys(s for s in secondary if s != subject))[:MAX_SECONDARY]
    return {"subject": subject, "secondary_subjects": secondary, "confidence": confidence,
            "rationale": str(data.get("rationale") or "").strip() or None, "gap": data.get("gap") or None}


def build_label(ctx: Context, q: dict, edition: str, parsed: dict | None, error: str | None,
                labeled_by: str, vision: bool) -> dict:
    """Turn a validated reply (or a failure) into a label entry; course and field come from the taxonomy."""
    tax = ctx.tax
    notes = []
    if parsed is None:
        subject, secondary, confidence, rationale, gap = None, [], "low", None, None
        notes.append(f"labeling failed: {error}")
    else:
        subject, secondary = parsed["subject"], parsed["secondary_subjects"]
        confidence, rationale, gap = parsed["confidence"], parsed["rationale"], parsed["gap"]
        if gap:
            notes.append(f"gap: {gap}")
    s = tax.subjects.get(subject)
    if s and q.get("source_field"):
        expected = tax.resolve_field(q["source_field"], ctx.source.labeling.field_aliases)
        if expected and expected != s.field:
            confidence = "low"
            notes.append(f"answer key area {q['source_field']!r} ({expected}) disagrees with field {s.field}")
    if q["figures"] and not vision and confidence == "high":
        confidence = "medium"
        notes.append("has figures the model did not see")
    return {
        "exam": int(edition) if edition.isdigit() else edition, "question": q["number"],
        "exam_section": q.get("exam_section"), "answer": q["answer"], "annulled": q["annulled"],
        "field": s and s.field, "course": s and s.course, "subject": subject,
        "secondary_subjects": secondary, "confidence": confidence,
        "labeled_by": labeled_by, "prompt_version": PROMPT_VERSION,
        "note": "; ".join(notes) or None,
        "rationale": rationale, "gap": gap, "content_hash": q["content_hash"],
    }


@dataclass
class Usage:
    calls: int = 0
    cached: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost: float = 0.0
    lock: threading.Lock = field(default_factory=threading.Lock)

    def add(self, reply: llm.Reply) -> None:
        with self.lock:
            self.calls += 1
            self.prompt_tokens += reply.prompt_tokens
            self.completion_tokens += reply.completion_tokens
            self.cost += reply.cost

    def report(self, model: str) -> str:
        cost = f", cost ${self.cost:.4f}" if self.cost else " (cost not reported by the provider)"
        return (f"{model}: {self.calls} API call(s), {self.cached} cached; "
                f"{self.prompt_tokens} prompt + {self.completion_tokens} completion tokens{cost}")


class Labeler:
    def __init__(self, ctx: Context, model: str, key: str, vision: bool = False):
        self.ctx, self.model, self.key, self.vision = ctx, model, key, vision
        self.usage = Usage()
        self.system = system_prompt(ctx.source)
        self.taxonomy_text = taxonomy_block(ctx.tax)

    def cache_path(self, q: dict) -> Path:
        key = "|".join([q["content_hash"], self.model, str(PROMPT_VERSION), str(self.ctx.tax.version),
                        "vision" if self.vision else "text"])
        return self.ctx.paths.label_cache / f"{hashlib.sha256(key.encode()).hexdigest()}.json"

    def messages(self, q: dict, edition: str) -> list[dict]:
        taxonomy_part = {"type": "text", "text": self.taxonomy_text}
        if self.model.startswith("anthropic/"):  # Anthropic needs an explicit breakpoint to cache the taxonomy
            taxonomy_part["cache_control"] = {"type": "ephemeral"}
        content = [taxonomy_part, {"type": "text", "text": question_block(q, edition, self.ctx.source, self.vision)}]
        if self.vision:
            content += [llm.image_part((self.ctx.paths.exam_dir / fig["path"]).read_bytes()) for fig in q["figures"]]
        return [{"role": "system", "content": self.system}, {"role": "user", "content": content}]

    def call(self, messages: list[dict]) -> str:
        reply = llm.chat(self.model, messages, self.key)
        self.usage.add(reply)
        return reply.text

    def label(self, q: dict, edition: str) -> dict:
        """One request per question, plus one retry that sends the validation error back."""
        cache = self.cache_path(q)
        if cache.is_file():
            attempts = read_json(cache)["attempts"]
            with self.usage.lock:
                self.usage.cached += 1
        else:
            messages = self.messages(q, edition)
            attempts = [self.call(messages)]
            try:
                parse_reply(attempts[0], self.ctx.tax)
            except LabelError as e:
                messages += [{"role": "assistant", "content": attempts[0] or ""},
                             {"role": "user", "content": f"Your answer was invalid: {e}. Reply again with JSON only."}]
                attempts.append(self.call(messages))
            write_json(cache, {"model": self.model, "prompt_version": PROMPT_VERSION,
                               "taxonomy_version": self.ctx.tax.version, "uid": q["uid"], "attempts": attempts})
        parsed, error = None, None
        for reply in attempts:
            try:
                parsed = parse_reply(reply, self.ctx.tax)
                break
            except LabelError as e:
                error = str(e)
        return build_label(self.ctx, q, edition, parsed, error, f"model:{self.model}", self.vision)


def load_labels(path: Path) -> dict[int, dict]:
    return {l["question"]: l for l in read_json(path)["labels"]} if path.is_file() else {}


def save_labels(path: Path, labels: dict[int, dict], tax: Taxonomy) -> None:
    write_json(path, {"taxonomy_version": tax.version, "labels": [labels[n] for n in sorted(labels)]})


def label_edition(edition: str, labeler: Labeler, force: bool, workers: int) -> None:
    paths = labeler.ctx.paths
    exam = read_json(paths.exam(edition))
    path = paths.labels(edition)
    labels = load_labels(path)

    todo = []
    for q in exam["questions"]:
        current = labels.get(q["number"])
        if current and current["labeled_by"] == "human":
            continue  # never overwrite a human label
        stale = current and current.get("content_hash") != q["content_hash"]
        if force or not current or stale:
            todo.append(q)
    print(f"{edition}: labeling {len(todo)} of {len(exam['questions'])} question(s)", file=sys.stderr)

    def one(q: dict) -> dict | None:
        try:
            return labeler.label(q, edition)
        except llm.LLMError as e:  # not cached: the next run retries it
            print(f"warning: {edition} Q{q['number']}: {e}", file=sys.stderr)
            return None

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for label in pool.map(one, todo):
            if label:
                labels[label["question"]] = label
    save_labels(path, labels, labeler.ctx.tax)
    failed = [l["question"] for l in labels.values() if l["subject"] is None]
    print(f"{edition}: wrote {path}" + (f" ({len(failed)} failed: {failed})" if failed else ""), file=sys.stderr)


def import_labels(ctx: Context, edition: str, file: Path, as_human: bool = False) -> None:
    """Labels produced in a Claude Code session (see export-batch), validated like model replies.
    `as_human`: the labels were decided by a person (e.g. an Anki deck's sub-decks), so they are recorded like
    `set-label` corrections: labeled_by human, confidence not capped for figures, never overwritten."""
    data = read_json(file)
    items = data["labels"] if isinstance(data, dict) else data
    by_number = {q["number"]: q for q in read_json(ctx.paths.exam(edition))["questions"]}
    labels = load_labels(ctx.paths.labels(edition))
    for item in items:
        q = by_number.get(int(item["question"]))
        if q is None:
            print(f"warning: question {item['question']} is not in exams/{edition}.json; skipped", file=sys.stderr)
            continue
        if labels.get(q["number"], {}).get("labeled_by") == "human":
            continue
        try:
            parsed, error = parse_reply(json.dumps(item), ctx.tax), None
        except LabelError as e:
            parsed, error = None, str(e)
        labels[q["number"]] = build_label(ctx, q, edition, parsed, error, "human" if as_human else "claude-code",
                                          vision=as_human)
    save_labels(ctx.paths.labels(edition), labels, ctx.tax)
    missing = sorted(set(by_number) - set(labels))
    print(f"{edition}: imported {len(items)} label(s) into {ctx.paths.labels(edition)}"
          + (f"; still unlabeled: {missing}" if missing else ""), file=sys.stderr)


def export_batch(ctx: Context, edition: str) -> Path:
    exam = read_json(ctx.paths.exam(edition))
    name = ctx.source.name
    parts = [
        f"# Labeling batch: {ctx.source.title} {edition}\n",
        "Label every question below following the rules. Write the result to "
        f"`batch_{edition}_labels.json` as a JSON list with one object per question:\n",
        '`{"question": 1, "subject": "...", "secondary_subjects": [], "confidence": "high", '
        '"rationale": "...", "gap": null}`\n',
        f"Then run `python -m ingest import-labels --exam {name} --edition {edition} "
        f"--file batch_{edition}_labels.json`.\n",
        "## Rules\n", "\n".join(f"{i}. {r}" for i, r in enumerate(rules(ctx.source), 1)) + "\n",
        "## Taxonomy\n", "```", ctx.tax.prompt_listing(), "```\n", "## Questions\n",
    ]
    for q in exam["questions"]:
        parts += [f"### Question {q['number']}\n", question_block(q, edition, ctx.source, vision=False) + "\n"]
    out = ctx.paths.batch(edition)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(parts), encoding="utf-8")
    return out


def set_label(ctx: Context, edition: str, number: int, subject: str, secondary: list[str], confidence: str,
              note: str | None) -> dict:
    """Record a human correction (labeled_by: human), validated like model output."""
    q = next((q for q in read_json(ctx.paths.exam(edition))["questions"] if q["number"] == number), None)
    if q is None:
        raise SystemExit(f"error: question {number} is not in exams/{edition}.json")
    parsed = parse_reply(json.dumps({"subject": subject, "secondary_subjects": secondary,
                                     "confidence": confidence}), ctx.tax)
    label = build_label(ctx, q, edition, parsed, None, "human", vision=True)
    label["confidence"], label["note"] = confidence, note  # a human decision is not capped
    labels = load_labels(ctx.paths.labels(edition))
    labels[number] = label
    save_labels(ctx.paths.labels(edition), labels, ctx.tax)
    return label
