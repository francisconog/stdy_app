"""Everything specific to the GRE Mathematics Subject Test practice books (ETS)."""
import re

from ingest.core.figures import BOX_PROMPT
from ingest.sources.base import LabelingContext, Rights

NAME = "gre_math"
TITLE = "GRE Mathematics"
N_QUESTIONS = 66
SECTIONS = {1: [1, 66]}  # a single block; ETS reports calculus / algebra / additional topics, not by number

# raw/<form>/Practice_<form>.pdf and Answer_Key_<form>.pdf
QUESTIONS_PDF = "Practice_*.pdf"
ANSWERS_PDF = "Answer_Key_*.pdf"

# answer key rows: "1 B 84 36 A 47" = question, correct answer, % of examinees answering correctly (twice per row)
KEY_TRIPLE = re.compile(r"(?<![\d.])(\d{1,2})\s+([A-E])\s+(\d{1,3})(?![\d.])")

# page selection: question pages have numbered questions in the text layer, or are scans (a large image)
SCRATCH_PAGE = re.compile(r"SCRATCH\s*WORK", re.IGNORECASE)
NUMBERED_QUESTION = re.compile(r"(?m)^\s*\d{1,2}\.\s")
SCAN_AREA = 0.2  # share of the page covered by images above which a page counts as scanned

QUESTION_HEADER = re.compile(r"^\s*\**QUESTION\s+(\d{1,2})\**\s*[–.:-]\s*", re.MULTILINE)
QUESTION_LINE = re.compile(r"^\**QUESTION\s+(\d+)", re.MULTILINE)
# "Questions 28–30 are based on the following information." introduces a passage shared by several questions
GROUP_INTRO = re.compile(r"^\**Questions\s+(\d+)\s*[–-]\s*(\d+)\s+(?:are|refer)\b.*$", re.MULTILINE | re.IGNORECASE)
TRANSCRIBE_PROMPT = f"""Transcribe the GRE Mathematics Test questions on this page image to Markdown.
- Start each question on a new line with "QUESTION N – " (N = the number printed on the page), then the statement.
- Put each answer choice on its own line as "(A) ...", "(B) ...", in order, even when the page prints them side \
by side.
- Write all mathematics in LaTeX: inline $...$, display $$...$$ (integrals, limits, fractions, matrices, sets such \
as $\\mathbb{{R}}$, Greek letters).
- Keep Roman-numeral statements (I., II., III.) on separate lines.
- {BOX_PROMPT}
- If the page begins with the end of a question from the previous page, transcribe that text first, before any \
QUESTION line.
- Leave out the test directions, page numbers, "GO ON TO THE NEXT PAGE", "SCRATCHWORK" and similar page furniture.
Reply with only the transcription: no code fences, no commentary."""

RIGHTS = Rights(
    status="restricted",
    holder="Educational Testing Service (ETS)",
    basis=("ETS practice books are copyrighted and offered for personal test preparation; the pages state that "
           "copying or reuse is illegal. Do not republish questions, figures or transcriptions."),
    notice="Unauthorized copying or reuse of any part of this page is illegal.",
    url="https://www.ets.org/gre/test-takers/subject-tests/prepare.html",
)

LABELING = LabelingContext(
    description="the GRE Mathematics Subject Test (ETS), a multiple-choice exam on undergraduate mathematics",
    language="en",
    section_names={1: "Mathematics"},
)
