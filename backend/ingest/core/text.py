"""Text repairs for PDF extraction: LaTeX accent artifacts, ligatures, bullets, super/subscripts."""
import re
import unicodedata

PUA = f"{chr(0xE000)}-{chr(0xF8FF)}"  # Unicode private use area (font-specific glyphs)

# Symbol/Wingdings bullets come through as private-use glyphs (e.g. U+F0B7); make them list items
PUA_BULLET = re.compile(rf"^(\s*)[{PUA}]\s*", re.MULTILINE)
# Symbol-font bracket/brace pieces of matrices (U+F8E5..U+F8FF)
SYMBOL_PIECES = re.compile(f"[{chr(0xF8E5)}-{chr(0xF8FF)}]")
# control characters and private-use glyphs: a text layer full of them is unreadable (custom encodings)
GARBAGE = re.compile(rf"[\x00-\x08\x0b-\x1f\x7f-\x9f{PUA}]")

# LaTeX-made PDFs emit accents as separate spacing characters before the letter: "fun¸c˜ao", "´e"
LATEX_ACCENTS = {"´": chr(0x301), "˜": chr(0x303), "ˆ": chr(0x302), "`": chr(0x300), "¸": chr(0x327), "¨": chr(0x308)}
LATEX_ACCENT = re.compile(r"([´˜ˆ`¸¨])\s?([A-Za-zı])")
LIGATURES = {"ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl", "Æ": "fi"}  # "ConÆra" in POSCOMP 2010

SUPERSCRIPT = str.maketrans(
    "0123456789+-−=()abcdefghijklmnoprstuvwxyz",
    "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻⁼⁽⁾ᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖʳˢᵗᵘᵛʷˣʸᶻ",
)
SUBSCRIPT = str.maketrans(
    "0123456789+-−=()aehijklmnoprstuvx",
    "₀₁₂₃₄₅₆₇₈₉₊₋₋₌₍₎ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ",
)
SCRIPT_SIZE = 0.8  # a span at most this fraction of the line's main font size is a script
RAISE_PT = 1.0  # baseline this far (pt) above the main baseline = superscript; otherwise subscript


def fix_bullets(text: str) -> str:
    return PUA_BULLET.sub(r"\1- ", text)


def fix_text(text: str) -> str:
    """Rejoin LaTeX accents with their letters and expand ligatures."""
    text = LATEX_ACCENT.sub(lambda m: unicodedata.normalize(
        "NFC", ("i" if m[2] == "ı" else m[2]) + LATEX_ACCENTS[m[1]]), text)
    for lig, plain in LIGATURES.items():
        text = text.replace(lig, plain)
    return text


def to_script(text: str, sup: bool) -> str:
    """Unicode super/subscript when every character has one, else ^{...} / _{...}."""
    table = SUPERSCRIPT if sup else SUBSCRIPT
    converted = text.translate(table)
    if all(c != o or c.isspace() for c, o in zip(converted, text)):
        return converted
    return ("^{" if sup else "_{") + text + "}"


def fold(text: str) -> str:
    """Case- and accent-insensitive form for comparisons."""
    text = unicodedata.normalize("NFKD", text.casefold())
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).split())


def unreadable(text: str, threshold: float = 0.05) -> bool:
    """True when the text layer is mostly garbage (custom font encodings)."""
    return len(GARBAGE.findall(text)) > threshold * max(len(text), 1)


def strip_fences(text: str) -> str:
    """Remove a code fence the model wrapped around its whole reply; code blocks inside the reply stay (a page
    can start or end with one)."""
    text = text.strip()
    m = re.fullmatch(r"```\w*\n(.*?)\n?```", text, re.DOTALL)
    return m[1] if m and m[1].count("```") % 2 == 0 else text
