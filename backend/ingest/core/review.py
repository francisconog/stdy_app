"""Write the human review queue: questions with uncertain labels, gaps, parse warnings or figures."""
from pathlib import Path

from ingest.core.label import Context, load_labels
from ingest.paths import read_json


def _needs_review(q: dict, label: dict | None) -> list[str]:
    if label is None:
        return ["not labeled"]
    if label["labeled_by"] == "human":
        return ["content changed after the human label"] if label.get("content_hash") not in (None, q["content_hash"]) else []
    reasons = []
    if label["subject"] is None:
        reasons.append("labeling failed")
    if label["confidence"] in ("low", "medium"):
        reasons.append(f"{label['confidence']} confidence")
    if label.get("gap"):
        reasons.append("taxonomy gap")
    if q["warnings"]:
        reasons.append("parse warnings")
    if q["figures"]:
        reasons.append("has figures")
    if label.get("note") and "answer key area" in label["note"]:
        reasons.append("disagrees with the answer key area")
    return reasons


def write_review(ctx: Context, edition: str, stem_chars: int = 600) -> tuple[Path, int]:
    paths, tax = ctx.paths, ctx.tax
    exam = read_json(paths.exam(edition))
    labels = load_labels(paths.labels(edition))
    out = [f"# Review queue: {ctx.source.title} {edition}\n",
           "To correct a label (it becomes `labeled_by: human` and is never overwritten):\n",
           f"`python -m ingest set-label --exam {ctx.source.name} --edition {edition} --question N --subject <id> "
           "[--secondary <id> ...]`\n"]
    if exam["exam"]["warnings"]:
        out += ["## Exam warnings\n"] + [f"- {w}" for w in exam["exam"]["warnings"]] + [""]
    count = 0
    for q in exam["questions"]:
        label = labels.get(q["number"])
        reasons = _needs_review(q, label)
        if not reasons:
            continue
        count += 1
        stem = q["stem"] if len(q["stem"]) <= stem_chars else q["stem"][:stem_chars].rstrip() + " …"
        answer = "annulled" if q["annulled"] else q["answer"]
        out += [f"## Q{q['number']} — {', '.join(reasons)}\n", stem, ""]
        out += [f"- {a['letter']}) {a['text']}" for a in q.get("alternatives", [])]
        out += [f"- ({i['label']}) {i['text']}" for i in q.get("items", [])]
        out += ["", f"**Answer:** {answer}"]
        if q["warnings"]:
            out.append(f"**Parse warnings:** {'; '.join(q['warnings'])}")
        if label and label["subject"]:
            s = tax.subjects.get(label["subject"])
            secondary = ", ".join(label["secondary_subjects"]) or "none"
            out.append(f"**Proposed:** `{label['subject']}` ({s.name(ctx.source.labeling.language) if s else '?'}), "
                       f"secondary: {secondary}, confidence: {label['confidence']}, by {label['labeled_by']}")
        if label and label.get("rationale"):
            out.append(f"**Rationale:** {label['rationale']}")
        if label and label.get("note"):
            out.append(f"**Note:** {label['note']}")
        out.append("")
    path = paths.review(edition)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out), encoding="utf-8")
    return path, count
