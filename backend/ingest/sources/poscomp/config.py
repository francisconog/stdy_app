"""Everything POSCOMP-specific: booklet formats, page furniture, sections, labeling context."""
import re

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
FIGURE_MARKER = "[FIGURA]"
TRANSCRIBE_PROMPT = f"""Transcribe this exam page to Markdown, in the original language (Portuguese).
- Start each question with "QUESTÃO N – " (N = its number), then the statement.
- Put each alternative on its own line as "A) ...", "B) ...", etc., in order.
- Write mathematics in LaTeX: inline $...$, display $$...$$. Keep code and pseudocode line breaks.
- Where the page has a figure or diagram, write {FIGURE_MARKER} on its own line.
- Leave out page headers, footers, page numbers and exam instructions.
Reply with only the transcription: no code fences, no commentary."""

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
