"""Compare model labels with a reviewed reference (gold) set."""
from pathlib import Path

from ingest.paths import read_json

TARGETS = {"field": 0.95, "course": 0.90, "subject": 0.75}


def evaluate(labels_path: Path, gold_path: Path) -> tuple[str, bool]:
    """Return a markdown report and whether the targets are met on the high-confidence gold subset."""
    model = {l["question"]: l for l in read_json(labels_path)["labels"]}
    gold = {l["question"]: l for l in read_json(gold_path)["labels"]}
    common = sorted(set(gold) & set(model))

    def metrics(numbers: list[int]) -> dict[str, float]:
        n = len(numbers) or 1
        m = {k: sum(model[q][k] == gold[q][k] for q in numbers) / n for k in TARGETS}
        m["gold in model primary+secondary"] = sum(
            gold[q]["subject"] in [model[q]["subject"], *model[q]["secondary_subjects"]] for q in numbers) / n
        return m

    high = [q for q in common if gold[q]["confidence"] == "high"]
    rows = {"all": metrics(common), "gold high-confidence": metrics(high)}
    passed = all(rows["gold high-confidence"][k] >= t for k, t in TARGETS.items())

    lines = [f"# Evaluation: {labels_path.name} vs {gold_path.name}\n",
             f"Compared {len(common)} question(s); {len(high)} with high-confidence gold labels.",
             f"Missing from the model labels: {sorted(set(gold) - set(model))}\n" if set(gold) - set(model) else "",
             "| subset | n | field | course | subject | gold in primary+secondary |",
             "|---|---|---|---|---|---|"]
    for name, nums in (("all", common), ("gold high-confidence", high)):
        m = rows[name]
        lines.append(f"| {name} | {len(nums)} | {m['field']:.0%} | {m['course']:.0%} | {m['subject']:.0%} "
                     f"| {m['gold in model primary+secondary']:.0%} |")
    lines.append("\nTargets on the high-confidence subset: "
                 + ", ".join(f"{k} ≥ {t:.0%} ({'ok' if rows['gold high-confidence'][k] >= t else 'MISSED'})"
                             for k, t in TARGETS.items()))

    lines += ["\n## Disagreements (subject)\n",
              "| Q | gold (confidence) | model (confidence) | model rationale |", "|---|---|---|---|"]
    for q in common:
        g, m = gold[q], model[q]
        if g["subject"] != m["subject"]:
            gs = g["subject"] + (f" + {', '.join(g['secondary_subjects'])}" if g["secondary_subjects"] else "")
            ms = str(m["subject"]) + (f" + {', '.join(m['secondary_subjects'])}" if m["secondary_subjects"] else "")
            rationale = (m.get("rationale") or m.get("note") or "").replace("|", "\\|")
            lines.append(f"| {q} | {gs} ({g['confidence']}) | {ms} ({m['confidence']}) | {rationale} |")
    return "\n".join(l for l in lines if l is not None), passed
