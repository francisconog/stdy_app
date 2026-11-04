"""Remove page furniture (booklet codes, timestamps, running headers, section headings) from markdown."""
import math
import re
from collections import defaultdict
from dataclasses import dataclass, field

ALTERNATIVE = re.compile(r"^\s*\(?[A-Ea-e]\)")


def line_regex(pattern: str) -> re.Pattern:
    # tolerate markdown decoration around the line: **...**, # ...
    return re.compile(rf"[#*\s]*(?:{pattern})[*\s]*")


@dataclass
class CleanResult:
    text: str
    headings: list[tuple[int, int]] = field(default_factory=list)  # (section, line index in `text`)
    removed: int = 0


def clean(markdown: str, noise_patterns: list[str], section_headings: dict[int, str]) -> CleanResult:
    """Drop lines fully matching a noise pattern; drop section headings anywhere (even mid-question),
    recording where they were for the section sanity check."""
    noise = [line_regex(p) for p in noise_patterns]
    headings = {s: line_regex(p) for s, p in section_headings.items()}
    out: list[str] = []
    result = CleanResult(text="")
    for line in markdown.replace("\f", "\n").split("\n"):
        section = next((s for s, rx in headings.items() if rx.fullmatch(line)), None)
        if section is not None:
            result.headings.append((section, len(out)))
            result.removed += 1
        elif any(rx.fullmatch(line) for rx in noise):
            result.removed += 1
        else:
            out.append(line)
    result.text = "\n".join(out)  # blank-line runs are collapsed per question; keeps heading line numbers valid
    return result


def detect_noise(markdown: str, known_patterns: list[str], question_header: re.Pattern,
                 min_share: float = 0.3) -> list[tuple[str, int]]:
    """Lines repeated on at least `min_share` of the pages that no known pattern covers. Report only."""
    pages = markdown.split("\f")
    if len(pages) < 3:
        return []
    known = [line_regex(p) for p in known_patterns]
    seen: dict[str, set[int]] = defaultdict(set)
    for i, page in enumerate(pages):
        for line in page.split("\n"):
            if len(line.strip()) >= 4:
                seen[" ".join(line.split())].add(i)
    threshold = max(3, math.ceil(min_share * len(pages)))
    candidates = [
        (line, len(on)) for line, on in seen.items()
        if len(on) >= threshold and not ALTERNATIVE.match(line) and not question_header.match(line)
        and not any(rx.fullmatch(line) for rx in known)
    ]
    return sorted(candidates, key=lambda c: -c[1])
