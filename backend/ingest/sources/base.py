"""The interface every exam family implements. See ingest/README.md for how to add one."""
import sys
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from ingest.paths import EXAMS, FLASHCARDS, Paths


@dataclass
class LabelingContext:
    """What the labeling prompt needs to know about the exam."""
    description: str  # e.g. "POSCOMP, the Brazilian national exam for graduate admission in Computer Science"
    language: str = "en"  # language of the questions; taxonomy names are shown in it (review, app)
    section_names: dict[int, str] = field(default_factory=dict)
    # exam-specific illustrations of the rules, inserted into the system prompt
    scenario_example: str = ""  # rule 1: what is tested vs. the scenario it is wrapped in
    section_example: str = ""  # rule 2: a question whose subject sits outside its exam section
    # folded prefixes of answer-key areas -> taxonomy field id, for the source_field check
    field_aliases: dict[str, str] = field(default_factory=dict)


RIGHTS_STATUSES = {
    "redistributable": "may be republished (public domain, open license, or explicit permission)",
    "restricted": "copyrighted; keep for personal study, never republish or share outside the app's owner",
    "unknown": "no license or permission found; treat as restricted until confirmed",
}


@dataclass
class Rights:
    """Copyright metadata copied into every exam JSON, so the app can decide what it may display or share."""
    status: str  # see RIGHTS_STATUSES
    holder: str  # who holds the rights
    basis: str  # why this status: license, notice, or what was (not) found
    notice: str | None = None  # copyright notice as printed in the material, if any
    url: str | None = None  # where the material or its terms are published

    def __post_init__(self):
        if self.status not in RIGHTS_STATUSES:
            raise ValueError(f"unknown rights status {self.status!r}; expected one of {list(RIGHTS_STATUSES)}")


@dataclass
class ExtractOptions:
    questions: bool = True  # booklets -> markdown + figures
    answers: bool = True  # answer key PDFs -> JSON
    force: bool = False  # overwrite existing outputs (they may hold paid LLM fixes)
    llm: bool = False  # transcribe unreadable pages with a vision model
    fix_equations: bool = False  # rewrite flagged math as LaTeX with a vision model
    model: str = ""
    api_key: str | None = None


class ExamSource(ABC):
    name: str  # folder under data/<kind>/, CLI --exam value: "poscomp"
    title: str  # shown in prompts and reports: "POSCOMP"
    labeling: LabelingContext
    rights: Rights
    item_type: str = "question"  # "flashcard": each item is scheduled on its own (content.models.ItemType)
    board: str | None = None  # who writes the exam: a slug of ingest/boards.py ("sbc", "ets", "fgv", ...)

    def board_for(self, edition: str) -> str | None:
        """Who wrote this edition; override when the board changed over the years."""
        return self.board

    def rights_for(self, edition: str, paths: Paths) -> dict:
        """The source's rights, with per-edition overrides from exam.yaml (`rights: {status: ..., basis: ...}`)."""
        merged = {**vars(self.rights), **(paths.exam_config(edition).get("rights") or {})}
        return vars(Rights(**merged))

    @property
    def kind(self) -> str:
        """The folder under data/ holding this source: flashcards for decks, exams for the rest."""
        return FLASHCARDS if self.item_type == "flashcard" else EXAMS

    def paths(self, root=None) -> Paths:
        return Paths(self.name, root, self.kind) if root else Paths(self.name, kind=self.kind)

    def editions(self, paths: Paths) -> list[str]:
        return paths.editions()

    @abstractmethod
    def can_extract(self, edition: str, paths: Paths) -> bool:
        """The edition has source files (PDFs) to extract from."""

    @abstractmethod
    def extract(self, edition: str, paths: Paths, opts: ExtractOptions) -> None:
        """Source files -> intermediate artifacts in raw/<edition>/ (markdown, figures, answer key JSON).
        The slow step, and the only one that may call an LLM."""

    def replace_figures(self, edition: str, paths: Paths) -> None:
        """Re-place the PDF figures in the extracted Markdown, keeping its text (`extract --figures-only`): free,
        and keeps paid LLM fixes. Only for sources that anchor PDF figures in Markdown (core/figures.py)."""
        print(f"  {self.name} doesn't anchor PDF figures in Markdown; nothing to do", file=sys.stderr)

    @abstractmethod
    def can_parse(self, edition: str, paths: Paths) -> bool:
        """The edition has the artifacts `parse` needs."""

    @abstractmethod
    def parse(self, edition: str, paths: Paths, media_dir=None) -> dict:
        """Artifacts -> exam dict in the format of ingest/model.py. Deterministic and cheap; copies figures
        to media/<edition>/ (or media_dir)."""
