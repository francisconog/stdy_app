"""Answer keys from PDF: number/answer pairs read row by row.

Layouts change a lot (one pair per table row, a grid of "01 - D" cells, "1. (a)", "1-a", transposed grids,
several keys in one file), but a question number and its answer always sit on the same visual row, left
to right. Words are grouped into rows by position and each row is scanned for pairs. A question number
that repeats starts a new key (e.g. two exam types), labelled with the heading row above it.

Output format (one JSON file per PDF):
    {"source": "gabarito_2026.pdf",
     "keys": [{"label": "1 - Mestrado/Doutorado",
               "answers": [{"question": 1, "answer": "D", "annulled": false,
                            "field": null, "course": null, "subject": null}, ...]}]}
"""
import json
import re
import sys
from pathlib import Path

import pymupdf

from ingest.core import llm
from ingest.core.text import strip_fences

MAX_QUESTION = 100
ROW_TOLERANCE = 3  # pt: words whose vertical centres are this close share a row
# number, optional separator, then the answer: "1 B", "01 - D", "1- B", "1. (a)", "1-a", "2 Anulada", "4 ∗".
# Lowercase answers only count after a separator or in parentheses, so prose like "DDD 51 e 0800" isn't read
# as question 51 = E.
PAIR = re.compile(
    r"(?<![\w/.,:-])(?P<num>\d{1,3})\s*"
    r"(?:\(\s*(?P<paren>[A-Ea-e*∗])\s*\)"
    r"|\.\s*\(\s*(?P<dotparen>[A-Ea-e])\s*\)"
    r"|(?:[-–.:]\s*)?(?P<upper>[A-E*∗]|(?i:(?:questão\s+)?anulad[ao]))(?![\w])"
    r"|[-–.:]\s*(?P<lower>[a-e])(?![\w]))"
)
NOT_A_LABEL = re.compile(r"quest|respost|anulad|assinatura|http|fechar|gabarito", re.IGNORECASE)
TRANSCRIBE_PROMPT = """Transcribe all the text on this page, one visual row per line, reading each \
row left to right and the rows top to bottom. In tables, put every cell of a row on the same line, \
separated by two spaces. Copy the text exactly (keep symbols like * as they are). Reply with only the \
transcription: no code fences, no commentary."""


def page_rows(page: pymupdf.Page) -> list[str]:
    """Group the page's words into visual rows (top to bottom), each read left to right."""
    rows: list[list[tuple]] = []
    centre = None
    for w in sorted(page.get_text("words"), key=lambda w: ((w[1] + w[3]) / 2, w[0])):
        c = (w[1] + w[3]) / 2
        if centre is None or abs(c - centre) > ROW_TOLERANCE:
            rows.append([])
            centre = c
        rows[-1].append(w)
    return [" ".join(w[4] for w in sorted(r, key=lambda w: w[0])) for r in rows]


def llm_rows(page: pymupdf.Page, model: str, key: str) -> list[str]:
    reply = llm.vision(model, key, TRANSCRIBE_PROMPT, [page.get_pixmap(dpi=200).tobytes("png")])
    print(f"  page {page.number + 1}: transcribed with {model}" + (f" (${reply.cost:.4f})" if reply.cost else ""),
          file=sys.stderr)
    return [line for line in strip_fences(reply.text).splitlines() if line.strip()]


def untranspose(rows: list[str]) -> list[str]:
    """Merge a row of question numbers with the row of answers right below it ("1 2 3" / "D A B")."""
    out, i = [], 0
    while i < len(rows):
        nums, answers = rows[i].split(), rows[i + 1].split() if i + 1 < len(rows) else []
        if (len(nums) >= 3 and len(nums) == len(answers) and all(n.isdigit() for n in nums)
                and all(re.fullmatch(r"[A-E*∗]", a) for a in answers)):
            out.append("  ".join(f"{n} {a}" for n, a in zip(nums, answers)))
            i += 2
        else:
            out.append(rows[i])
            i += 1
    return out


def parse_rows(rows: list[str]) -> list[dict]:
    """Turn rows into answer keys; a repeated question number starts a new key."""
    rows = untranspose(rows)
    keys: list[dict] = []
    seen: set[int] = set()
    label = None
    for row in rows:
        pairs = [m for m in PAIR.finditer(row) if 1 <= int(m["num"]) <= MAX_QUESTION]
        if not pairs:
            if row.strip() and not NOT_A_LABEL.search(row) and re.search(r"[^\W\d_]{3,}", row):
                label = row.strip()
            continue
        for m in pairs:
            num = int(m["num"])
            if not keys or num in seen:
                keys.append({"label": label, "answers": []})
                seen = set()
            seen.add(num)
            raw = next(v for k, v in m.groupdict().items() if k != "num" and v)
            annulled = raw in ("*", "∗") or "anulad" in raw.lower()
            # a table with one pair per row may carry the subject area after the answer
            area = row[m.end():].strip() if len(pairs) == 1 else ""
            keys[-1]["answers"].append({
                "question": num,
                "answer": None if annulled else raw.upper(),
                "annulled": annulled,
                "field": area if re.fullmatch(r"[^\W\d_][\w\s,/()-]*", area) else None,
                "course": None,
                "subject": None,
            })
    return keys


def check(keys: list[dict]) -> list[str]:
    if not keys:
        return ["no answers found"]
    problems = []
    for key in keys:
        nums = [a["question"] for a in key["answers"]]
        where = f"[{key['label'] or 'key'}]"
        if missing := sorted(set(range(1, max(nums) + 1)) - set(nums)):
            problems.append(f"{where} missing question(s) {missing}")
        if nums != sorted(nums):
            problems.append(f"{where} questions out of order")
    return problems


def extract(pdf: Path, use_llm: bool = False, model: str = llm.DEFAULT_MODEL, key: str | None = None) -> list[dict]:
    """Answer keys found in the PDF. Scanned pages (no text layer) are transcribed when `use_llm`."""
    rows: list[str] = []
    for page in pymupdf.open(pdf):
        if page.get_text("words"):
            rows += page_rows(page)
        elif use_llm:
            rows += llm_rows(page, model, key)
        else:
            print(f"warning: {pdf.name} page {page.number + 1} has no text layer (scanned?); "
                  "rerun with --llm to transcribe it", file=sys.stderr)
    return parse_rows(rows)


def write(path: Path, source_name: str, keys: list[dict]) -> str:
    """Write the JSON file; return a one-line summary."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"source": source_name, "keys": keys}, ensure_ascii=False, indent=2), encoding="utf-8")
    return ", ".join(f"{k['label'] or 'key'}: {len(k['answers'])} ({sum(a['annulled'] for a in k['answers'])} annulled)"
                     for k in keys) or "empty"


def is_empty(path: Path) -> bool:
    """An answer key file without answers (e.g. written from a scanned PDF before --llm) counts as missing."""
    try:
        return not any(k["answers"] for k in json.loads(path.read_text(encoding="utf-8"))["keys"])
    except (OSError, ValueError, KeyError):
        return True
