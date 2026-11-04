"""Load and validate the shared taxonomy (data/taxonomy.yaml): field > course > subject, a `requires` DAG,
names in several languages, and official syllabus phrases per exam."""
from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path

import yaml

from ingest.core.text import fold as _fold

DEFAULT_LANGUAGE = "en"


class TaxonomyError(ValueError):
    pass


Names = dict[str, str]  # language -> name


def _names(value, languages: list[str]) -> Names:
    """`name: {en: ..., pt: ...}`; a plain string (v1 files) counts for every language."""
    return dict(value) if isinstance(value, dict) else {lang: value for lang in languages}


def _pick(names: Names, lang: str) -> str:
    return names.get(lang) or names.get(DEFAULT_LANGUAGE) or next(iter(names.values()))


@dataclass(frozen=True)
class Subject:
    id: str
    names: Names
    field: str
    course: str
    course_names: Names
    syllabus: dict[str, tuple[str, ...]]  # exam -> official phrases, in that exam's language
    requires: tuple[str, ...]

    def name(self, lang: str = DEFAULT_LANGUAGE) -> str:
        return _pick(self.names, lang)

    def course_name(self, lang: str = DEFAULT_LANGUAGE) -> str:
        return _pick(self.course_names, lang)


@dataclass
class Taxonomy:
    version: int
    languages: list[str]
    fields: dict[str, Names]  # field id -> names
    courses: dict[str, tuple[Names, str]]  # course id -> (names, field id)
    subjects: dict[str, Subject]  # file order

    def prompt_listing(self) -> str:
        """One subject per line: id | course | subject (other languages) | syllabus phrases per exam.

        English names plus every exam's official phrases (each in its own language), so questions in any
        language find their wording. Stable across calls, for provider-side prompt caching."""
        lines = []
        for s in self.subjects.values():
            others = [n for lang, n in s.names.items() if lang != DEFAULT_LANGUAGE and n != s.name()]
            name = s.name() + (f" ({'; '.join(others)})" if others else "")
            phrases = "; ".join(f"{exam}: {', '.join(p)}" for exam, p in s.syllabus.items() if p)
            lines.append(f"{s.id} | {s.course_name()} | {name} | {phrases}")
        return "\n".join(lines)

    def subjects_for(self, exam: str) -> list[Subject]:
        """Subjects whose syllabus mentions this exam."""
        return [s for s in self.subjects.values() if s.syllabus.get(exam)]

    def resolve_field(self, text: str | None, aliases: dict[str, str] | None = None) -> str | None:
        """Map an answer key's free-text area ('MATEMáTICA', a course name such as 'Álgebra Linear') to a
        field id, in any language. `aliases` maps a folded prefix to a field id, e.g. {"tecnologia": "tec"}."""
        if not text:
            return None
        t = _fold(text)
        for fid, names in self.fields.items():
            if any(_fold(n) == t for n in names.values()):
                return fid
        for names, fid in self.courses.values():
            if any(_fold(n) == t for n in names.values()):
                return fid
        for prefix, fid in (aliases or {}).items():
            if t.startswith(prefix) and fid in self.fields:
                return fid
        return None


def load_taxonomy(path: Path) -> Taxonomy:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    languages = list(data.get("languages") or [DEFAULT_LANGUAGE])
    fields, courses, subjects, errors = {}, {}, {}, []
    for f in data["fields"]:
        fields[f["id"]] = _names(f["name"], languages)
        for c in f["courses"]:
            course_names = _names(c["name"], languages)
            courses[c["id"]] = (course_names, f["id"])
            for s in c["subjects"]:
                if s["id"] in subjects:
                    errors.append(f"duplicate subject id {s['id']}")
                    continue
                syllabus = s.get("syllabus") or {}
                if isinstance(syllabus, list):  # v1 files: a plain list of phrases
                    syllabus = {"": syllabus}
                subjects[s["id"]] = Subject(
                    id=s["id"], names=_names(s["name"], languages), field=f["id"], course=c["id"],
                    course_names=course_names, syllabus={k: tuple(v or ()) for k, v in syllabus.items()},
                    requires=tuple(s.get("requires") or ()),
                )
    tax = Taxonomy(version=data.get("version"), languages=languages, fields=fields, courses=courses,
                   subjects=subjects)
    errors += validate(tax)
    if errors:
        raise TaxonomyError(f"{path}: {len(errors)} problem(s):\n  " + "\n  ".join(errors))
    return tax


def validate(tax: Taxonomy) -> list[str]:
    errors = []
    for s in tax.subjects.values():
        errors += [f"{s.id} requires unknown subject {r}" for r in s.requires if r not in tax.subjects]

    # every name in every declared language
    named = [(fid, n) for fid, n in tax.fields.items()] + [(cid, n) for cid, (n, _) in tax.courses.items()]
    named += [(s.id, s.names) for s in tax.subjects.values()]
    for item, names in named:
        if missing := [lang for lang in tax.languages if not (names.get(lang) or "").strip()]:
            errors.append(f"{item} has no name in {', '.join(missing)}")

    # Kahn's algorithm: whatever never reaches in-degree 0 sits on a cycle
    indegree = {sid: 0 for sid in tax.subjects}
    dependents = defaultdict(list)
    for s in tax.subjects.values():
        for r in s.requires:
            if r in tax.subjects:
                indegree[s.id] += 1
                dependents[r].append(s.id)
    queue = deque(sid for sid, d in indegree.items() if d == 0)
    while queue:
        for dep in dependents[queue.popleft()]:
            indegree[dep] -= 1
            if indegree[dep] == 0:
                queue.append(dep)
    cyclic = sorted(sid for sid, d in indegree.items() if d > 0)
    if cyclic:
        errors.append(f"`requires` has a cycle through: {', '.join(cyclic)}")

    # list order inside a course is the study order, so it must respect `requires`
    position = {}
    for s in tax.subjects.values():
        position[s.id] = sum(1 for o in position if tax.subjects[o].course == s.course)
    for s in tax.subjects.values():
        for r in s.requires:
            if r in tax.subjects and tax.subjects[r].course == s.course and position[r] > position[s.id]:
                errors.append(f"{s.id} requires {r}, which is listed after it in {s.course}")
    return errors


def summary(tax: Taxonomy) -> dict:
    exams = sorted({e for s in tax.subjects.values() for e, p in s.syllabus.items() if e and p})
    return {
        "version": tax.version,
        "languages": tax.languages,
        "fields": len(tax.fields),
        "courses": len(tax.courses),
        "subjects": len(tax.subjects),
        "roots": sum(1 for s in tax.subjects.values() if not s.requires),
        "by_exam": {e: len(tax.subjects_for(e)) for e in exams},
    }
