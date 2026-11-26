"""GRE Mathematics Subject Test practice books: 66 questions, choices (A)-(E), one edition per ETS form.

raw/<form>/ holds Practice_<form>.pdf and Answer_Key_<form>.pdf. The questions are transcribed page by page
with a vision model (`extract --llm`): the text layers can't be trusted for math (Symbol-font glyphs come out
as letters, e.g. "p" for π, "Ú" for ∫) and GR9768 is a scan. Each page's transcription is kept in
raw/<form>/transcripts/page_NN.md, so re-runs only pay for missing pages and a page can be corrected by hand
and re-assembled for free (`extract` without --llm). Figures are cropped from the page using the bounding
boxes the model reports.

Optional raw/<form>/exam.yaml keys:
  pages          question pages to transcribe, e.g. "1-53" or "1,3,5-9" (1-based; default: detected)
  n_questions    default 66
"""
import re
import sys
from pathlib import Path

import pymupdf

from ingest.core import answer_keys, layout, llm
from ingest.core.assemble import MarkdownExamConfig, ParseError, build_exam
from ingest.core.figures import crop_figure_boxes, pixmap
from ingest.core.layout import normalize_transcription
from ingest.paths import Paths, parse_editions
from ingest.sources.base import ExamSource, ExtractOptions
from ingest.sources.gre_math import config


def _single(raw: Path, pattern: str) -> Path | None:
    files = sorted(raw.glob(pattern))
    return files[0] if len(files) == 1 else None


def question_pages(doc: pymupdf.Document, spec: str | None = None) -> list[int]:
    """0-based indices of the pages to transcribe: numbered questions in the text layer, or scanned pages.
    Scratch-work pages are skipped."""
    if spec:
        return [int(p) - 1 for p in parse_editions(str(spec)) if 0 < int(p) <= len(doc)]
    pages = []
    for page in doc:
        text = page.get_text()
        area = sum(r.width * r.height for img in page.get_images(full=True) for r in page.get_image_rects(img[0]))
        scanned = area >= config.SCAN_AREA * page.rect.width * page.rect.height
        if scanned or (config.NUMBERED_QUESTION.search(text) and not config.SCRATCH_PAGE.fullmatch(text.strip())):
            pages.append(page.number)
    return pages


def attach_shared_passages(markdown: str, edition: str) -> tuple[str, dict[int, str]]:
    """Move each shared passage ("Questions 28–30 are based on ...") from where it sits (after the previous
    question's last choice) to the start of every question it introduces, so each question stands alone.
    Returns the new markdown and {question number: group id}."""
    groups: dict[int, str] = {}
    for intro in reversed(list(config.GROUP_INTRO.finditer(markdown))):
        first, last = int(intro[1]), int(intro[2])
        nxt = config.QUESTION_HEADER.search(markdown, intro.end())
        end = nxt.start() if nxt else len(markdown)
        context = markdown[intro.end():end].strip()
        markdown = markdown[:intro.start()].rstrip() + "\n\n" + markdown[end:].lstrip()
        for n in range(first, last + 1):
            groups[n] = f"{edition}-q{first}-{last}"
            header = re.compile(rf"^(\s*\**QUESTION\s+{n}\**\s*[–.:-]\s*)", re.MULTILINE)
            markdown = header.sub(lambda m: f"{m[1]}{context}\n\n", markdown, count=1)
    return markdown, groups


def parse_answer_key(rows: list[str], form: str) -> list[dict]:
    triples = sorted({(int(n), a, int(p)) for row in rows for n, a, p in config.KEY_TRIPLE.findall(row)})
    return [{"label": f"Form {form}", "answers": [
        {"question": n, "answer": a, "annulled": False, "field": None, "course": None, "subject": None,
         "stats": {"p_correct": p}} for n, a, p in triples]}] if triples else []


class GreMathSource(ExamSource):
    name = config.NAME
    title = config.TITLE
    labeling = config.LABELING
    rights = config.RIGHTS
    board = "ets"

    def can_extract(self, edition: str, paths: Paths) -> bool:
        raw = paths.raw(edition)
        return any(raw.glob(config.QUESTIONS_PDF)) or any(raw.glob(config.ANSWERS_PDF))

    def extract(self, edition: str, paths: Paths, opts: ExtractOptions) -> None:
        raw = paths.raw(edition)
        if opts.fix_equations:
            print("  note: --fix-equations is ignored for GRE: --llm transcribes the pages with LaTeX math already",
                  file=sys.stderr)
        if opts.answers and (pdf := _single(raw, config.ANSWERS_PDF)):
            self._extract_answers(edition, pdf, opts)
        if opts.questions and (pdf := _single(raw, config.QUESTIONS_PDF)):
            self._extract_questions(edition, pdf, paths, opts)

    def _extract_answers(self, edition: str, pdf: Path, opts: ExtractOptions) -> None:
        out = pdf.with_suffix(".json")
        if out.exists() and not opts.force and not answer_keys.is_empty(out):
            print(f"  {out.name} exists; skipped (--force to redo)", file=sys.stderr)
            return
        rows = []
        for page in pymupdf.open(pdf):
            if page.get_text("words"):
                rows += answer_keys.page_rows(page)
            elif opts.llm:
                rows += answer_keys.llm_rows(page, opts.model, opts.api_key)
            else:
                print(f"  {pdf.name} page {page.number + 1}: no text layer; rerun with --llm", file=sys.stderr)
        keys = parse_answer_key(rows, edition)
        if not keys:
            print(f"  {pdf.name}: no answers found; nothing written", file=sys.stderr)
            return
        for problem in answer_keys.check(keys):
            print(f"  warning: {pdf.name} {problem}", file=sys.stderr)
        print(f"  wrote {out.name} ({answer_keys.write(out, pdf.name, keys)})", file=sys.stderr)

    def _extract_questions(self, edition: str, pdf: Path, paths: Paths, opts: ExtractOptions) -> None:
        raw = pdf.parent
        md_path = raw / f"{pdf.stem}.md"
        transcripts = raw / "transcripts"
        doc = pymupdf.open(pdf)
        pages = question_pages(doc, paths.exam_config(edition).get("pages"))
        missing = [p for p in pages if opts.force or not (transcripts / f"page_{p + 1:02d}.md").is_file()]
        if missing and not opts.llm:
            print(f"  {pdf.name}: {len(missing)} of {len(pages)} question page(s) not transcribed yet "
                  f"(pages {', '.join(str(p + 1) for p in missing)}); rerun with --llm", file=sys.stderr)
            return
        cost = 0.0
        for p in missing:
            out = transcripts / f"page_{p + 1:02d}.md"
            for attempt in (1, 2):  # no usable reply (e.g. the output budget ran out): try once more
                try:
                    reply = llm.vision(opts.model, opts.api_key, config.TRANSCRIBE_PROMPT,
                                       [pixmap(doc[p]).tobytes("png")])
                    break
                except llm.LLMError as e:
                    cost += e.cost
                    error = e
            else:
                kept = f"kept the earlier {out.name}" if out.is_file() else "not saved"
                print(f"  warning: {pdf.name} p{p + 1}: no reply twice ({error}); {kept}. Run --llm again (maybe "
                      f"with another --llm-model) or write {out.name} by hand", file=sys.stderr)
                continue
            cost += reply.cost
            transcripts.mkdir(exist_ok=True)
            out.write_text(reply.text, encoding="utf-8")
            print(f"  {pdf.name} p{p + 1}: transcribed" + (" (second try)" if attempt == 2 else "")
                  + (f" (${reply.cost:.4f})" if reply.cost else ""), file=sys.stderr)
        if gaps := [p + 1 for p in pages if not (transcripts / f"page_{p + 1:02d}.md").is_file()]:
            print(f"  {pdf.name}: pages {', '.join(map(str, gaps))} not transcribed; not assembled", file=sys.stderr)
            if cost:
                print(f"  cost: ${cost:.4f}", file=sys.stderr)
            return

        # assemble from the stored transcriptions (cheap; also picks up hand corrections)
        images_dir = raw / f"{pdf.stem}_images"
        parts, n_figures = [], 0
        for p in pages:
            text = (transcripts / f"page_{p + 1:02d}.md").read_text(encoding="utf-8")
            text, n = crop_figure_boxes(text, doc[p], images_dir, raw)
            n_figures += n
            parts.append(normalize_transcription(text))
        markdown = "\n\n".join(parts) + "\n"
        md_path.write_text(markdown, encoding="utf-8")
        found = sorted(int(n) for n in config.QUESTION_LINE.findall(markdown))
        expected = int(paths.exam_config(edition).get("n_questions", config.N_QUESTIONS))
        gaps = sorted(set(range(1, expected + 1)) - set(found))
        print(f"  wrote {md_path.name} ({len(found)} questions from {len(pages)} pages, {n_figures} figures"
              + (f"; missing {gaps}" if gaps else "") + (f"; cost ${cost:.4f}" if cost else "") + ")",
              file=sys.stderr)

    def can_parse(self, edition: str, paths: Paths) -> bool:
        return any(paths.raw(edition).glob("Practice_*.md"))

    def parse(self, edition: str, paths: Paths, media_dir=None) -> dict:
        raw, cfg = paths.raw(edition), paths.exam_config(edition)
        markdown = _single(raw, "Practice_*.md")
        key = _single(raw, "Answer_Key_*.json")
        if markdown is None:
            raise ParseError(f"{raw}: no Practice_*.md (run extract --llm)")
        if key is None:
            raise ParseError(f"{raw}: no Answer_Key_*.json (run extract)")
        text, groups = attach_shared_passages(markdown.read_text(encoding="utf-8"), edition)
        return build_exam(
            markdown=text, groups=groups,
            exam=self.name, title=self.title, edition=edition, markdown_path=markdown, exam_dir=paths.exam_dir,
            media_dir=media_dir or paths.media(edition), answer_key=key, answer_key_label=None,
            rights=self.rights_for(edition, paths),
            cfg=MarkdownExamConfig(question_header=config.QUESTION_HEADER, sections=config.SECTIONS,
                                   n_questions=int(cfg.get("n_questions", config.N_QUESTIONS))),
        )
