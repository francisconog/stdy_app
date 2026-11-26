"""Everything POSCOMP-specific: booklet formats, page furniture, sections, labeling context."""
import re

from ingest.core.figures import BOX_PROMPT
from ingest.sources.base import LabelingContext, Rights

NAME = "poscomp"
TITLE = "POSCOMP"
N_QUESTIONS = 70
DEFAULT_SECTIONS = {1: [1, 20], 2: [21, 50], 3: [51, 70]}
LAST_LEGACY_YEAR = 2015  # up to this year booklets go through the layout extractor, later ones through MarkItDown

# --- extracted markdown ---------------------------------------------------------------------------
# a leading "|" tolerates headers MarkItDown put in a table row (2018 Q7); exam.yaml can override
QUESTION_HEADER = re.compile(r"^\s*\|?\s*\**QUESTÃO\s+(\d{1,2})\**\s*[–-]\s*", re.MULTILINE)
QUESTION_LINE = re.compile(r"^\**QUESTÃO\s+(\d+)", re.MULTILINE)  # a question's first line, for the equation pass
QUESTION_PDF = re.compile(r"\s*QUESTÃO\s+(\d+)")  # the same header in the PDF text (modern booklets)
HEADER_FORMAT = "QUESTÃO {n:02d} – {rest}"  # what the legacy extractor writes

# Lines that fully match one of these are dropped. Extend per year with `noise_patterns:` in exam.yaml.
NOISE_PATTERNS = [
    r"\d+_POSCOMP_\w+",  # booklet code: 1091_POSCOMP_NS_DM
    r"\d{2}/\d{2}/\d{4}\s+\d{2}:\d{2}(:\d{2})?",  # print timestamp: 21/08/2026 17:29:30
    r"Execução:\s*\S.*",  # exam board: Execução: Fundatec
    r"EXAME POSCOMP \d{4}",  # running header
]
SECTION_HEADINGS = {
    1: r"MATEMÁTICA",
    2: r"FUNDAMENTOS DA COMPUTAÇÃO",
    3: r"TECNOLOGIA D[AE] COMPUTAÇÃO",
}
SECTION_NAMES = {1: "Matemática", 2: "Fundamentos da Computação", 3: "Tecnologia da Computação"}

# --- older booklets (layout extractor) -----------------------------------------------------------
BOOKLET_ORDER = ("matematica", "fundamentos", "tecnologia")  # multi-booklet years (2002, 2003)
HEADER_STYLES = {
    "numbered": re.compile(r"^(\d{1,2})\s*[.)](?:\s+(?=\S)|$)"),  # "1. Pode-se", "1) Considere", "13."
    "spaced": re.compile(r"^0?(\d{1,2})\s+(?=[A-ZÁÉÍÓÚÂÊÔÃÕÇ])"),  # "1 Considere" (2011, 2013)
    "bare": re.compile(r"^0?(\d{1,2})$"),  # a line with only the number (2012-2014)
    "questao": re.compile(r"^[▬\s]*QUEST[ÃA]O\s+0?(\d{1,2})\b[\s.:▬–-]*", re.IGNORECASE),
}
AREA_TAG = re.compile(r"^\[(?:[A-Z]{2,5})\]\s*")  # [MT], [MAT], [FUND] after the question number
LEGACY_SECTIONS = {  # canonical heading -> regex on the folded (lowercase, unaccented) row
    "MATEMÁTICA": re.compile(r"^(questoes de )?matematica$"),
    "FUNDAMENTOS DA COMPUTAÇÃO": re.compile(r"^(questoes de )?fundamentos da computacao$"),
    "TECNOLOGIA DA COMPUTAÇÃO": re.compile(r"^(questoes de )?tecnologia d[ae] computacao$"),
}
# --- transcribed booklets (extract --llm, see transcribe.py) ------------------------------------------
NO_QUESTIONS = "NO QUESTIONS"  # the reply for a page without questions (cover, instructions, blank)
TRANSCRIBE_PROMPT = f"""Transcribe the POSCOMP exam questions on this page image to Markdown, in the original \
language (Portuguese), exactly as printed.
- Start each question on a new line with "QUESTÃO N – " (N = the number printed on the page), then the statement.
- Put each alternative on its own line as "A) ...", "B) ...", in order, even when the page prints them side by side.
- Write all mathematics in LaTeX: inline $...$, display $$...$$ (fractions, roots, exponents, indices, sums, \
integrals, sets such as $\\mathbb{{R}}$, vectors as $\\vec{{v}}$, matrices as \\begin{{pmatrix}}...\\end{{pmatrix}} \
or with the brackets printed, logic connectives). A symbol with no standard form: the closest LaTeX symbol.
- Write tables (truth tables, operation tables, two-column matching lists) as Markdown tables.
- Keep code and pseudocode in a fenced code block, with its line breaks and indentation.
- Keep numbered or Roman-numeral statements (I., II., ...) and "( )" items on separate lines.
- Write a section heading printed on the page (MATEMÁTICA, FUNDAMENTOS DA COMPUTAÇÃO, TECNOLOGIA DA \
COMPUTAÇÃO) on its own line.
- {BOX_PROMPT}
- If the page begins with the end of a question from the previous page, transcribe that text first, before any \
QUESTÃO line.
- Leave out page headers and footers, page numbers, booklet codes and print dates, the exam board, \
instructions and "rascunho" areas. Write only what a reader sees: no hidden or white text.
- If the page has no exam questions (cover, instructions, blank or answer sheet), reply with exactly: \
{NO_QUESTIONS}
Reply with only the transcription: no code fences around it, no commentary."""
# added on the second try, after a transcription that doesn't match the page's text layer (see transcribe.py)
TRANSCRIBE_RETRY = """

Your previous transcription of this page was rejected: {problems}. Transcribe only what is printed on this page. \
For reference, this is the page's text extracted from the PDF: its words and question numbers are right, but its \
math, tables and line order may be broken, so take those from the image.
<<<
{text}
>>>"""

# --- rights ----------------------------------------------------------------------------------------------
RIGHTS = Rights(
    status="unknown",
    holder="Sociedade Brasileira de Computação (SBC)",
    basis=("SBC publishes past exams for free download but no license or permission to redistribute was found. "
           "Brazilian copyright law (Lei 9.610/98) reserves reproduction to the author by default; one TJ/SP "
           "decision held exam questions are not copyrightable, but it is not binding. Confirm with SBC, then set "
           "status to 'redistributable'."),
    url="https://www.sbc.org.br/poscomp",
)

# --- labeling ------------------------------------------------------------------------------------------
LABELING = LabelingContext(
    description="POSCOMP, the Brazilian national exam for graduate admission in Computer Science",
    language="pt",
    section_names=SECTION_NAMES,
    scenario_example=(
        "For example, a question framed as microservices on servers that asks for the number of valid orderings "
        "tests restricted permutations; a question framed as building an ML ensemble that asks how many ways to "
        "pick models tests combinations."),
    section_example="e.g. binary-to-decimal conversion in the math section is fund.cd.numeracao",
    field_aliases={"matematica": "mat", "fundamentos": "fund", "tecnologia": "tec"},
)
