"""Split cleaned markdown into questions and parse stem, alternatives and figures (single choice, A-E)."""
import filecmp
import hashlib
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

FIXED_FIGURES = "fixed_figures"  # next to the Markdown: hand-made figures that replace the pipeline's (same name)
ALTERNATIVE = re.compile(r"^\s*\(?([A-Ea-e])\)\s*")
FIGURE = re.compile(r"!\[(?P<caption>[^\]]*)\]\((?P<path>[^)\s]+)\)")


@dataclass
class RawQuestion:
    number: int
    body: str
    line: int  # line index of the header in the cleaned text


def split_questions(text: str, expected: int, pattern: re.Pattern) -> tuple[list[RawQuestion], list[str]]:
    """`pattern` matches a question header, with the question number as group 1."""
    heads = list(pattern.finditer(text))
    questions = []
    for i, m in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        questions.append(RawQuestion(int(m[1]), text[m.end():end], text.count("\n", 0, m.start())))

    errors = []
    numbers = [q.number for q in questions]
    if numbers != list(range(1, len(numbers) + 1)):
        dupes = sorted({n for n in numbers if numbers.count(n) > 1})
        gaps = sorted(set(range(1, max(numbers, default=0) + 1)) - set(numbers))
        errors.append(f"question numbers are not 1..N in order (duplicates {dupes}, gaps {gaps})")
        for n in gaps:  # a header damaged by a hand edit or the extractor ("Execução 34 – ..."): show where it is
            if m := re.search(rf"^\W*[^\W\d]+\W*\s+0?{n}\s*[–-].*$", text, re.MULTILINE):
                errors.append(f"Q{n}: this line looks like its header but doesn't match: {m[0].strip()[:80]!r}")
    if len(questions) != expected:
        errors.append(f"found {len(questions)} questions, expected {expected}")
    errors += [f"Q{q.number}: empty body" for q in questions if not q.body.strip()]
    return questions, errors


def normalize(lines: list[str]) -> str:
    """Collapse runs of spaces, except in code fences, $$...$$ blocks and indented (pseudocode) lines."""
    out, in_fence, in_math = [], False, False
    for line in lines:
        keep = in_fence or in_math or re.match(r"(\t| {2,})\S", line)
        if line.strip().startswith("```"):
            in_fence = not in_fence
            keep = True
        if line.count("$$") % 2:
            in_math = not in_math
            keep = True
        out.append(line.rstrip() if keep else " ".join(line.split()))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def find_alternatives(lines: list[str]) -> tuple[int, list[tuple[str, list[str]]]] | None:
    """Last run of lines starting A), B), C)... in order; returns (index of the A line, [(letter, lines)])."""
    marks = [(i, m[1].upper(), m.end()) for i, line in enumerate(lines) if (m := ALTERNATIVE.match(line))]
    for j in range(len(marks) - 1, -1, -1):
        if marks[j][1] != "A":
            continue
        run = [marks[j]]
        for mark in marks[j + 1:]:
            if mark[1] != chr(ord(run[-1][1]) + 1):
                break
            run.append(mark)
        if len(run) < 2:
            continue
        alternatives = []
        for k, (i, letter, start) in enumerate(run):
            end = run[k + 1][0] if k + 1 < len(run) else len(lines)
            alternatives.append((letter, [lines[i][start:]] + lines[i + 1:end]))
        return run[0][0], alternatives
    return None


def copy_figure(src: Path, media_dir: Path) -> Path:
    media_dir.mkdir(parents=True, exist_ok=True)
    dest = media_dir / src.name
    if not dest.exists() or not filecmp.cmp(src, dest, shallow=False):
        shutil.copy2(src, dest)
    return dest


def parse_question(raw: RawQuestion, uid: str, edition: str, md_dir: Path, media_dir: Path) -> dict:
    """Figures are copied to media_dir and linked as media/<edition>/<file> (relative to data/<kind>/<exam>/). A file of
    the same name in md_dir/fixed_figures/ (a figure fixed by hand) is used instead of the extracted one."""
    warnings, figures = [], []

    def relink(text: str) -> str:
        def sub(m: re.Match) -> str:
            src = md_dir / unquote(m["path"])
            if (fixed := md_dir / FIXED_FIGURES / src.name).is_file():
                src = fixed
            if not src.is_file():
                warnings.append(f"figure file not found: {m['path']}")
                return m.group(0)
            rel = f"media/{edition}/{copy_figure(src, media_dir).name}"
            figures.append({"path": rel, "caption": m["caption"]})
            return f"![{m['caption']}]({rel})"
        return FIGURE.sub(sub, text)

    lines = raw.body.split("\n")
    found = find_alternatives(lines)
    if found is None:
        warnings.append("no alternatives found")
        stem, alternatives = relink(normalize(lines)), []
    else:
        first, runs = found
        stem = relink(normalize(lines[:first]))
        alternatives = [{"letter": letter, "text": relink(normalize(text))} for letter, text in runs]
        warnings += [f"alternative {a['letter']} is empty" for a in alternatives if not a["text"]]
    if not stem:
        warnings.append("empty stem")

    hashed = stem + "\n" + "\n".join(f"{a['letter']}) {a['text']}" for a in alternatives)
    return {
        "uid": uid,
        "number": raw.number,
        "stem": stem,
        "alternatives": alternatives,
        "figures": figures,
        "content_hash": hashlib.sha256(hashed.encode("utf-8")).hexdigest(),
        "warnings": warnings,
    }
