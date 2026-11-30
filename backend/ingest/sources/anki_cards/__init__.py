"""Anki decks of true/false statements ("CERTO ou ERRADO"): one .apkg per edition, one question per note.

raw/<edition>/<deck>.apkg is an Anki export (with 'Support older Anki versions' checked). Each note of the deck's
note type has the fields Matéria (area), Assertiva (the statement) and Fundamentação (the verdict, CERTO or ERRADO,
then the explanation). Questions become single choice A) Certo / B) Errado, so the app can answer them as they
are; the rest of the Fundamentação is the question's default explanation.

`extract` (free, no LLM) converts the notes' HTML to Markdown and writes raw/<edition>/cards.json, the images to
raw/<edition>/images/, and raw/<edition>/deck_labels.json: the subject of each card from its sub-deck
(config.SUBJECTS), for `import-labels --as-human` instead of paying for `label`. Questions are numbered by note
creation time, and a number follows its note from one version of the deck to the next (`numbers` in cards.json:
every note id ever seen): cards added later get new numbers at the end, a deleted card's number is never reused,
and the other cards keep theirs, so students' progress stays on the right card.
"""
import hashlib
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from urllib.parse import quote, unquote

from ingest import model
from ingest.core.assemble import ParseError
from ingest.core.split import FIGURE, copy_figure
from ingest.paths import Paths, read_json, write_json
from ingest.sources.anki_cards import config
from ingest.sources.anki_cards.apkg import STYLE_TAGS, Package, PackageError, html_to_markdown, plain_text
from ingest.sources.base import ExamSource, ExtractOptions

PARSER_VERSION = 1
CARDS = "cards.json"
DECK_LABELS = "deck_labels.json"
IMAGES = "images"


def safe_name(name: str) -> str:
    """Media file name usable in a Markdown link, a URL and as a stored file, in ASCII ("nova defesa.png" ->
    "nova_defesa.png", "Tela às 16.07.png" -> "Tela_as_16.07.png"; decks may store accents decomposed)."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^\w.-]+", "_", ascii_name).strip("_") or "image"


def subdeck(deck: str) -> str:
    return " ".join(deck.split("::")[-1].split())


# words kept lower case inside a title ("Direito do Trabalho")
SMALL_WORDS = {"a", "o", "as", "os", "e", "de", "da", "do", "das", "dos", "em", "na", "no", "nas", "nos", "ao",
               "aos", "à", "às", "para", "por", "com"}
ROMAN = re.compile(r"(?=[ivxlc])(x{0,3})(ix|iv|v?i{0,3})")


def deck_title(deck: str) -> str:
    """The deck's display name from its Anki name: the top-level deck, without the author's handle, and in
    title case if it was all capitals ("LEGISLAÇÃO PENAL EXTRAVAGANTE - @amandapalaciomn::Lei 1" ->
    "Legislação Penal Extravagante"; "DIREITO PENAL II" -> "Direito Penal II")."""
    name = " ".join(deck.split("::")[0].split())
    name = re.sub(r"\s*[-–—|]?\s*@\w[\w.]*\s*$", "", name).strip(" -–—|") or name
    if name != name.upper():
        return name  # already written in mixed case: keep it as the author wrote it

    def word(i: int, w: str) -> str:
        if ROMAN.fullmatch(w):
            return w.upper()
        return w if i and w in SMALL_WORDS else w[:1].upper() + w[1:]

    return " ".join(word(i, w) for i, w in enumerate(name.lower().split()))


OPEN_TAG = r'<(?:u|mark|span)(?: class="[a-z-]+")?>'  # colors (apkg.STYLE_TAGS)


def split_verdict(justification: str) -> tuple[str | None, str]:
    """'**ERRADO.** Para o ...' -> ('ERRADO', 'Para o ...'): the first word, and the explanation that follows it.
    The verdict may be colored ('<span class="c-red">**ERRADO.**</span>'): its emphasis and colors go with it."""
    m = config.VERDICT.match(re.sub(r"[*\\]", "", STYLE_TAGS.sub("", justification)))
    word = m[1].upper() if m else None
    if word not in config.VERDICTS:
        return word, justification
    punctuation = r"(?:[ \t.,:;?–—-]|!(?!\[))*"  # "!" but not an image's "![...]"
    m = re.match(rf"\s*((?:{OPEN_TAG}|\*{{1,3}})*)\s*{word}\b{punctuation}", justification, flags=re.IGNORECASE)
    if m is None:  # the verdict is wrapped in something else; keep the text as it is
        return word, justification
    # what opened before the verdict and closes right after it goes with it ("**ERRADO.** ..."); what goes on after
    # it stays open ("**ERRADO. A família** ..." -> "**A família** ...")
    opened = re.findall(rf"{OPEN_TAG}|\*{{1,3}}", m[1])
    rest = justification[m.end():]
    while opened:
        last = opened[-1]
        closer = last if last.startswith("*") else f"</{re.match(r'<(\w+)', last)[1]}>"
        after = re.sub(rf"^{punctuation}", "", rest)
        if not after.startswith(closer) or (closer[0] == "*" and after[len(closer):].startswith("*")):
            break
        rest = after[len(closer):]
        opened.pop()
    rest = "".join(opened) + re.sub(rf"^{punctuation}", "", rest)
    previous = None
    while previous != rest:  # left empty: "**.**", "<span></span>"
        previous = rest
        rest = re.sub(rf"^(\s*(?:{OPEN_TAG})*)\s*(?<!\*)(\*{{1,3}})(?!\*)[ \t.,:;?–—-]+\2(?!\*){punctuation}", r"\1",
                      rest)
        rest = re.sub(rf"^(\s*(?:{OPEN_TAG})*)<(u|mark|span)(?: class=\"[a-z-]+\")?>{punctuation}</\2>{punctuation}",
                      r"\1", rest)
    rest = re.sub(rf"^((?:{OPEN_TAG}|\*{{1,3}})+)\s+", r"\1", rest)  # "** A família**" -> "**A família**"
    return word, rest.strip()


def card_numbers(notes, previous: dict | None) -> dict[str, int]:
    """Note id -> card number. Notes the previous version had keep their numbers (`numbers`, or its cards for a
    cards.json written before it was kept); new ones get the next numbers, in creation order. The map keeps every
    note ever seen, so a deleted card's number isn't given to another one."""
    numbers: dict[str, int] = {}
    if previous:
        numbers = {k: int(v) for k, v in (previous.get("numbers") or {}).items()}
        for c in previous.get("cards", []):
            numbers.setdefault(str(c["note_id"]), c["number"])
    last = max(numbers.values(), default=0)
    for n in notes:
        if str(n.id) not in numbers:
            last += 1
            numbers[str(n.id)] = last
    return numbers


class AnkiCardsSource(ExamSource):
    name = config.NAME
    title = config.TITLE
    labeling = config.LABELING
    rights = config.RIGHTS
    item_type = "flashcard"

    @staticmethod
    def _package(raw: Path) -> Path | None:
        files = sorted(raw.glob(config.PACKAGE))
        if len(files) > 1:
            print(f"  {raw}: {len(files)} .apkg files; put one deck per edition", file=sys.stderr)
        return files[0] if len(files) == 1 else None

    def can_extract(self, edition: str, paths: Paths) -> bool:
        return any(paths.raw(edition).glob(config.PACKAGE))

    def extract(self, edition: str, paths: Paths, opts: ExtractOptions) -> None:
        raw = paths.raw(edition)
        if opts.llm or opts.fix_equations:
            print("  note: --llm/--fix-equations are ignored for Anki decks: the cards are text already", file=sys.stderr)
        if not opts.questions:
            return  # the answers are in the cards themselves
        out = raw / CARDS
        if out.exists() and not opts.force:
            print(f"  {out.name} exists; skipped (--force to redo)", file=sys.stderr)
            return
        if (apkg := self._package(raw)) is None:
            return
        try:
            package = Package(apkg)
        except PackageError as e:
            print(f"  error: {e}", file=sys.stderr)
            return

        images_dir = raw / IMAGES
        copied: set[str] = set()

        def image(src: str) -> str | None:
            name = unquote(src)
            data = package.media(name)
            if data is None:
                return None
            target = images_dir / safe_name(name)
            if name not in copied:
                images_dir.mkdir(exist_ok=True)
                target.write_bytes(data)
                copied.add(name)
            return f"{IMAGES}/{quote(target.name)}"

        wanted = (config.STATEMENT_FIELD, config.ANSWER_FIELD)
        notes = [n for n in package.notes if all(f in n.fields for f in wanted)]
        if skipped := len(package.notes) - len(notes):
            types = sorted({n.note_type for n in package.notes if n not in notes})
            print(f"  {apkg.name}: {skipped} note(s) of other note types skipped ({', '.join(types)}): "
                  f"they lack the fields {' / '.join(wanted)}", file=sys.stderr)
        numbers = card_numbers(notes, read_json(out) if out.is_file() else None)
        cards = sorted(({
            "number": numbers[str(n.id)], "note_id": n.id, "guid": n.guid, "deck": n.deck, "subdeck": subdeck(n.deck),
            "area": plain_text(n.fields.get(config.AREA_FIELD, "")) or None, "tags": n.tags,
            "statement": html_to_markdown(n.fields[config.STATEMENT_FIELD], image),
            "justification": html_to_markdown(n.fields[config.ANSWER_FIELD], image),
        } for n in notes), key=lambda c: c["number"])
        write_json(out, {"source": apkg.name, "cards": cards, "numbers": numbers})

        labels, unmapped = [], {}
        for c in cards:
            if subject := config.SUBJECTS.get(c["subdeck"]):
                labels.append({"question": c["number"], "subject": subject, "secondary_subjects": [],
                               "confidence": "high", "rationale": f"Anki sub-deck: {c['subdeck']}", "gap": None})
            else:
                unmapped[c["subdeck"]] = unmapped.get(c["subdeck"], 0) + 1
        write_json(raw / DECK_LABELS, labels)
        decks = {}
        for c in cards:
            decks[c["subdeck"]] = decks.get(c["subdeck"], 0) + 1
        print(f"  wrote {out.name} ({len(cards)} cards from {len(decks)} sub-decks, {len(copied)} images) and "
              f"{DECK_LABELS} ({len(labels)} labels)", file=sys.stderr)
        for name, n in unmapped.items():
            print(f"  warning: sub-deck {name!r} ({n} cards) has no subject in config.SUBJECTS; not labeled",
                  file=sys.stderr)

    def can_parse(self, edition: str, paths: Paths) -> bool:
        return (paths.raw(edition) / CARDS).is_file()

    def parse(self, edition: str, paths: Paths, media_dir=None) -> dict:
        raw = paths.raw(edition)
        source = raw / CARDS
        if not source.is_file():
            raise ParseError(f"{raw}: no {CARDS} (run extract)")
        cards = read_json(source)["cards"]
        if not cards:
            raise ParseError(f"{source.name} has no cards")
        media_dir = media_dir or paths.media(edition)
        questions = [self._question(c, edition, raw, media_dir) for c in cards]
        return {
            "exam": {
                "exam": self.name,
                "title": self.title,
                "edition": edition,
                # the deck's name: the importer uses it for the edition's title unless one was set in the app
                "edition_title": deck_title(Counter(c["deck"] for c in cards).most_common(1)[0][0]),
                "year": None,  # editions are deck versions ("1"), not years
                "rights": self.rights_for(edition, paths),
                "source": source.relative_to(paths.exam_dir).as_posix(),
                "n_questions": len(questions),
                "n_alternatives": len(config.ALTERNATIVES),
                "sections": {"1": [questions[0]["number"], questions[-1]["number"]]},
                "parser_version": PARSER_VERSION,
                "warnings": [],
            },
            "questions": [model.question(**q) for q in questions],
        }

    def _question(self, card: dict, edition: str, raw: Path, media_dir: Path) -> dict:
        warnings, figures = [], []

        def relink(text: str) -> str:
            def sub(m: re.Match) -> str:
                src = raw / unquote(m["path"])
                if not src.is_file():
                    warnings.append(f"figure file not found: {m['path']}")
                    return m.group(0)
                rel = f"media/{edition}/{copy_figure(src, media_dir).name}"
                if rel not in [f["path"] for f in figures]:
                    figures.append({"path": rel, "caption": m["caption"]})
                return f"![{m['caption']}]({rel})"
            return FIGURE.sub(sub, text)

        stem = relink(config.INSTRUCTION.sub("", card["statement"]).strip())
        verdict, explanation = split_verdict(card["justification"])
        answer = config.VERDICTS.get(verdict)
        if not stem:
            warnings.append("empty stem")
        if answer is None:
            warnings.append(f"no answer: the Fundamentação starts with {verdict!r}, expected "
                            f"{' or '.join(config.VERDICTS)}")
        alternatives = [dict(a) for a in config.ALTERNATIVES]
        hashed = stem + "\n" + "\n".join(f"{a['letter']}) {a['text']}" for a in alternatives)
        return {
            "uid": f"{self.name}-{edition}-{card['number']:03d}",
            "number": card["number"],
            "kind": "single_choice",
            "exam_section": 1,
            "stem": stem,
            "alternatives": alternatives,
            "figures": figures,
            "answer": answer,
            "annulled": False,
            "source_field": card.get("area"),
            "explanation": relink(explanation),
            "content_hash": hashlib.sha256(hashed.encode("utf-8")).hexdigest(),
            "warnings": warnings,
        }
