"""Vision pass that rewrites flagged math as LaTeX, one question at a time, with safety checks."""
import re
import sys
from collections import Counter

import pymupdf

from ingest.core import llm
from ingest.core.figures import pixmap
from ingest.core.text import strip_fences

# Signs that the text layer flattened or scrambled math: math symbols, math-italic letters,
# super/subscript digits, combining overlines (Boolean complement), exponents glued to a variable
# ("O(n2)"), stray short lines ("2", "(3)"), and justified lines split into one word per paragraph.
# Letters from scripts that never occur in these exams come from math fonts with a broken mapping.
# Unicode math that extracts intact (∈, ≤, ∩) is deliberately not a hint: it is already exact.
BROKEN_FONT = f"{chr(0x590)}-{chr(0xDFF)}{chr(0x1000)}-{chr(0x137F)}"
MATH_HINT = re.compile(
    rf"[{BROKEN_FONT}]|[∫∑∏√∂∇∞≈≡⊕⊗]|[\U0001D400-\U0001D7FF]|[²³¹⁰-⁹₀-₉]|{chr(0x305)}"
    r"|[a-zA-Z]\d\)|^\s*[\d()]{1,3}\s*$|log\s*$|(?:^\S{1,15}\n\n){3}",
    re.MULTILINE,
)
MAX_WORD_DRIFT = 0.15  # reject a reply whose non-math words differ from the original by more than this
PROMPT = """The image(s) show question {num} of an exam. Below is its Markdown, extracted from the \
PDF text layer. Mathematical notation (exponents, subscripts, overlines, integral limits, fractions, \
sums, logarithms, sets) may be flattened or scrambled across lines, and words of justified lines \
may be split out of order.

Rewrite the Markdown so every mathematical expression matches the image, written in LaTeX: \
inline as $...$, display as $$...$$. Rules:
- Change only the mathematical notation, and restore the word order where the extraction scrambled \
it. Keep all other wording, the language, and the answer options and their order exactly as they are.
- Keep every image line (![...](...)) exactly as it is.
- Keep lines that don't appear in the image (e.g. page headers/footers) as they are.
- Reply with only the corrected Markdown: no code fences, no commentary.

Markdown:
{markdown}"""

Clips = dict[int, list[tuple[pymupdf.Page, pymupdf.Rect]]]  # question number -> page regions


def word_drift(original: str, reply: str) -> float:
    """Share of prose words added or removed by the reply.

    Math inside $...$ is ignored, and so are words with capitals: in the raw text those are mostly
    variables (ABCD, F) that the reply legitimately moves into LaTeX.
    """
    def words(s: str) -> Counter:
        s = re.sub(r"\$\$.*?\$\$|\$.*?\$", " ", s, flags=re.S)
        return Counter(w for w in re.findall(r"[^\W\d_]{3,}", s) if w.islower())
    a, b = words(original), words(reply)
    return sum(((a - b) + (b - a)).values()) / max(sum(a.values()), 1)


def fix_equations(markdown: str, header: re.Pattern, clips: Clips, model: str, key: str) -> str:
    """Rewrite the math of flagged questions as LaTeX with a vision LLM; keep the rest untouched.

    `header` matches a question's first line (group 1 = number); `clips` gives the page regions to show."""
    heads = list(header.finditer(markdown))
    if not heads:
        print("warning: no question headings found; skipping equation pass", file=sys.stderr)
        return markdown

    out, prev, fixed, cost = [], 0, 0, 0.0
    for i, head in enumerate(heads):
        start, end = head.start(), heads[i + 1].start() if i + 1 < len(heads) else len(markdown)
        segment = markdown[start:end]
        num = int(head[1])
        out.append(markdown[prev:start])
        prev = end
        body = segment.rstrip()
        if not MATH_HINT.search(body) or num not in clips:
            out.append(segment)
            continue

        print(f"fixing equations in question {num}...", file=sys.stderr)
        images = [pixmap(page, r).tobytes("png") for page, r in clips[num]]
        try:
            reply = llm.vision(model, key, PROMPT.format(num=num, markdown=body), images)
        except llm.LLMError as e:
            print(f"warning: question {num} left unchanged ({e})", file=sys.stderr)
            out.append(segment)
            continue
        cost += reply.cost

        text = strip_fences(reply.text)
        links = re.findall(r"!\[[^\]]*\]\([^)]+\)", body)
        if not header.match(text.lstrip("# ")) or any(link not in text for link in links):
            print(f"warning: question {num} left unchanged (reply dropped the heading or an image link)", file=sys.stderr)
            out.append(segment)
            continue
        drift = word_drift(body, text)
        if drift > MAX_WORD_DRIFT:
            print(f"warning: question {num} left unchanged (reply changed {drift:.0%} of the non-math words)", file=sys.stderr)
            out.append(segment)
            continue
        out.append(text + segment[len(body):])
        fixed += 1

    out.append(markdown[prev:])
    print(f"Equation pass: {fixed} question(s) rewritten with {model}"
          + (f", cost ${cost:.4f}" if cost else ""), file=sys.stderr)
    return "".join(out)
