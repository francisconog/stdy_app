"""Registry of exam families. To add one, implement ExamSource (see base.py and ingest/README.md) and list it here."""
from ingest.sources.anki_cards import AnkiCardsSource
from ingest.sources.base import ExamSource
from ingest.sources.gre_math import GreMathSource
from ingest.sources.poscomp import PoscompSource

SOURCES: dict[str, ExamSource] = {s.name: s for s in [PoscompSource(), GreMathSource(), AnkiCardsSource()]}


def get(name: str) -> ExamSource:
    try:
        return SOURCES[name]
    except KeyError:
        raise SystemExit(f"error: unknown exam {name!r}; available: {', '.join(SOURCES)}") from None
