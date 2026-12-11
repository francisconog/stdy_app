"""Tests that read backend/data/: exam PDFs and pipeline outputs, which stay out of git (copyrighted exams, rights
unknown, paid LLM work; see backend/docs/security.md).

On the developer's machine the files are there and these tests run. Anywhere else (CI, a fresh clone) they're
skipped, naming the missing path, instead of failing or passing against an empty database.
"""
import pytest

from ingest.paths import DEFAULT_DATA_DIR

POSCOMP_2026 = "exams/poscomp/exams/2026.json"  # imported by the app tests as their content


def missing(*paths: str) -> list[str]:
    """The paths (relative to backend/data/) that aren't on this machine."""
    return [p for p in paths if not (DEFAULT_DATA_DIR / p).exists()]


def _reason(absent: list[str]) -> str:
    return "needs " + ", ".join(f"backend/data/{p}" for p in absent) + " (not in git)"


def needs_data(*paths: str) -> pytest.MarkDecorator:
    """Mark a test that reads these paths: it's skipped when one of them is missing."""
    absent = missing(*paths)
    return pytest.mark.skipif(bool(absent), reason=_reason(absent))


def require_data(*paths: str) -> None:
    """The same from inside a fixture or a helper: skips every test that uses it."""
    if absent := missing(*paths):
        pytest.skip(_reason(absent))
