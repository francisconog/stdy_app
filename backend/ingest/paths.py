"""Data folder layout: data/taxonomy.yaml (shared) and data/<exam>/{raw/<edition>/, exams/, labels/, gold/, media/, ...}."""
import argparse
import json
from dataclasses import dataclass
from pathlib import Path

import yaml

DEFAULT_DATA_DIR = Path(__file__).resolve().parents[1] / "data"


@dataclass(frozen=True)
class Paths:
    exam_name: str
    root: Path = DEFAULT_DATA_DIR

    @property
    def exam_dir(self) -> Path:
        return self.root / self.exam_name

    @property
    def taxonomy(self) -> Path:
        return self.root / "taxonomy.yaml"  # one taxonomy for all exams

    @property
    def label_cache(self) -> Path:
        return self.exam_dir / "cache" / "labels"

    def raw(self, edition: str) -> Path:
        return self.exam_dir / "raw" / edition

    def exam(self, edition: str) -> Path:
        return self.exam_dir / "exams" / f"{edition}.json"

    def labels(self, edition: str) -> Path:
        return self.exam_dir / "labels" / f"{edition}.json"

    def media(self, edition: str) -> Path:
        return self.exam_dir / "media" / edition

    def review(self, edition: str) -> Path:
        return self.exam_dir / "review" / f"{edition}.md"

    def batch(self, edition: str) -> Path:
        return self.exam_dir / "batches" / f"batch_{edition}.md"

    def gold(self, edition: str) -> Path:
        return self.exam_dir / "gold" / f"labels_{edition}.json"

    def exam_config(self, edition: str) -> dict:
        """Optional raw/<edition>/exam.yaml with per-edition overrides (keys depend on the source)."""
        path = self.raw(edition) / "exam.yaml"
        return (yaml.safe_load(path.read_text(encoding="utf-8")) or {}) if path.is_file() else {}

    def editions(self) -> list[str]:
        """Folders under raw/, years first in numeric order."""
        raw = self.exam_dir / "raw"
        names = [p.name for p in raw.iterdir() if p.is_dir()] if raw.is_dir() else []
        return sorted(names, key=lambda n: (not n[:4].isdigit(), n))


def parse_editions(spec: str) -> list[str]:
    """argparse type for --edition/--year: '2002-2005,2010' -> ['2002', '2003', '2004', '2005', '2010'].
    Numeric ranges are expanded; anything else ('2017-tipo1', 'practice-1') is taken literally."""
    editions = []
    for part in spec.replace(" ", "").split(","):
        lo, _, hi = part.partition("-")
        if lo.isdigit() and hi.isdigit():
            if int(hi) < int(lo):
                raise argparse.ArgumentTypeError(f"invalid range: {part!r} (use e.g. 2002-2015)")
            editions += [str(y) for y in range(int(lo), int(hi) + 1)]
        elif part:
            editions.append(part)
        else:
            raise argparse.ArgumentTypeError(f"invalid edition list: {spec!r}")
    return editions


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
