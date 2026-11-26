"""POSCOMP (SBC): 70 questions in three sections, one edition per year.

raw/<year>/ holds the PDFs (caderno*.pdf, gabarito*.pdf) and, after `extract`, caderno_<year>.md with its
figures and gabarito*.json. Optional raw/<year>/exam.yaml keys:
  caderno            markdown to parse when there are several booklets (2017: caderno_2017_tipo1.md)
  answer_key_file    answer key JSON to use instead of the only gabarito*.json
  answer_key         label of the key to use when the file has several (2017: "TIPO 1")
  n_questions        default 70
  sections           {1: [1, 20], 2: [21, 50], 3: [51, 70]} by default (2008 differs)
  noise_patterns     extra page-furniture line regexes
  question_pattern   question header regex, number as group 1

`extract --llm` transcribes the question pages with a vision model instead of reading the text layer (which
flattens tables, matrices and fractions); see transcribe.py. Once a booklet is transcribed, `extract` rebuilds
its markdown from the stored transcriptions (free) and --fix-equations no longer applies to it.
"""
import re
import sys
from pathlib import Path

from ingest import model
from ingest.core import answer_keys
from ingest.core.assemble import MarkdownExamConfig, ParseError, build_exam
from ingest.paths import Paths
from ingest.sources.base import ExamSource, ExtractOptions
from ingest.sources.poscomp import config, legacy, modern


class PoscompSource(ExamSource):
    name = config.NAME
    title = config.TITLE
    labeling = config.LABELING
    rights = config.RIGHTS
    board = "sbc"  # the exam's owner

    def board_for(self, edition: str) -> str | None:
        """Fundatec has applied POSCOMP for SBC since 2016 (named in those booklets); SBC before."""
        year = model.edition_year(edition)
        return "fundatec" if year and year >= 2016 else self.board

    def can_extract(self, edition: str, paths: Paths) -> bool:
        return any(paths.raw(edition).glob("caderno*.pdf")) or any(paths.raw(edition).glob("gabarito*.pdf"))

    def extract(self, edition: str, paths: Paths, opts: ExtractOptions) -> None:
        raw = paths.raw(edition)
        if opts.questions:
            # a transcription replaces the text-layer markdown, and is re-assembled whenever extract runs (free)
            if edition.isdigit() and int(edition) <= config.LAST_LEGACY_YEAR:
                md = raw / f"caderno_{edition}.md"
                if md.exists() and not opts.force and not opts.llm and not legacy.transcribed(raw):
                    print(f"  {md.name} exists; skipped (--force to redo)", file=sys.stderr)
                else:
                    legacy.extract(edition, raw, opts)
            else:
                parsed = self.caderno(edition, paths).stem
                for pdf in sorted(raw.glob("caderno*.pdf")):
                    md = raw / f"{pdf.stem}.md"
                    if "marcado" in pdf.stem:
                        continue
                    # only the booklet parse reads is transcribed (2017 has two versions of the exam)
                    transcribed = (opts.llm and pdf.stem == parsed) or modern.transcribed(pdf)
                    if md.exists() and not opts.force and not transcribed:
                        print(f"  {md.name} exists; skipped (--force to redo)", file=sys.stderr)
                        continue
                    modern.extract(pdf, raw, opts, transcribed=transcribed)
        if opts.answers:
            for pdf in sorted(raw.glob("gabarito*.pdf")):
                out = raw / f"{pdf.stem}.json"
                if out.exists() and not opts.force and not answer_keys.is_empty(out):
                    print(f"  {out.name} exists; skipped (--force to redo)", file=sys.stderr)
                    continue
                keys = answer_keys.extract(pdf, opts.llm, opts.model, opts.api_key)
                if not keys:
                    print(f"  {pdf.name}: no answers found; nothing written", file=sys.stderr)
                    continue
                for problem in answer_keys.check(keys):
                    print(f"  warning: {pdf.name} {problem}", file=sys.stderr)
                print(f"  wrote {out.name} ({answer_keys.write(out, pdf.name, keys)})", file=sys.stderr)

    def replace_figures(self, edition: str, paths: Paths) -> None:
        raw = paths.raw(edition)
        if edition.isdigit() and int(edition) <= config.LAST_LEGACY_YEAR:
            legacy.replace_figures(edition, raw)
            return
        for pdf in sorted(raw.glob("caderno*.pdf")):
            if "marcado" not in pdf.stem:
                modern.replace_figures(pdf, raw)

    def caderno(self, edition: str, paths: Paths) -> Path:
        return paths.raw(edition) / paths.exam_config(edition).get("caderno", f"caderno_{edition}.md")

    def can_parse(self, edition: str, paths: Paths) -> bool:
        return self.caderno(edition, paths).is_file()

    def answer_key(self, edition: str, paths: Paths) -> Path:
        cfg, raw = paths.exam_config(edition), paths.raw(edition)
        files = [raw / cfg["answer_key_file"]] if "answer_key_file" in cfg else sorted(raw.glob("gabarito*.json"))
        if len(files) != 1 or not files[0].is_file():
            raise ParseError(f"{raw}: expected one gabarito*.json, found {[f.name for f in files]} "
                             "(run extract, or set answer_key_file in exam.yaml)")
        return files[0]

    def parse(self, edition: str, paths: Paths, media_dir=None) -> dict:
        cfg = paths.exam_config(edition)
        caderno = self.caderno(edition, paths)
        if not caderno.is_file():
            raise ParseError(f"{caderno} not found (run extract first)")
        header = re.compile(cfg["question_pattern"], re.MULTILINE) if "question_pattern" in cfg else config.QUESTION_HEADER
        sections = {int(s): list(r) for s, r in (cfg.get("sections") or config.DEFAULT_SECTIONS).items()}
        return build_exam(
            exam=self.name, title=self.title, edition=edition, markdown_path=caderno, exam_dir=paths.exam_dir,
            media_dir=media_dir or paths.media(edition),
            answer_key=self.answer_key(edition, paths), answer_key_label=cfg.get("answer_key"),
            rights=self.rights_for(edition, paths),
            cfg=MarkdownExamConfig(
                question_header=header, sections=sections, n_questions=int(cfg.get("n_questions", config.N_QUESTIONS)),
                noise_patterns=config.NOISE_PATTERNS + list(cfg.get("noise_patterns") or []),
                section_headings=config.SECTION_HEADINGS,
            ),
        )
