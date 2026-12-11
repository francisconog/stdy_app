"""python -m ingest <command> [--exam NAME] [--edition 2002-2015 | --all] — see ingest/README.md."""
import argparse
import os
import sys
from pathlib import Path

from ingest import sources
from ingest.core import llm
from ingest.core.assemble import ParseError
from ingest.core.taxonomy import TaxonomyError, load_taxonomy, summary
from ingest.paths import DEFAULT_DATA_DIR, Paths, parse_editions, write_json
from ingest.sources.base import ExamSource, ExtractOptions

NEEDS = {  # what each command needs per edition, and how to describe it when missing
    "extract": ("source files", lambda src, p, e: src.can_extract(e, p)),
    "parse": ("extracted markdown (run extract)", lambda src, p, e: src.can_parse(e, p)),
    "exam": ("exams/<edition>.json (run parse)", lambda src, p, e: p.exam(e).is_file()),
    "labels": ("labels/<edition>.json (run label)", lambda src, p, e: p.labels(e).is_file()),
}


def editions(args, source: ExamSource, paths: Paths, need: str) -> list[str]:
    what, ok = NEEDS[need]
    if args.all:
        found = [e for e in source.editions(paths) if ok(source, paths, e)]
        if not found:
            sys.exit(f"error: no {source.name} edition has {what}")
        return found
    if not args.edition:
        sys.exit("error: pass --edition (e.g. 2026, 2002-2015 or 2004,2010) or --all")
    wanted = list(dict.fromkeys(e for group in args.edition for e in group))
    for e in wanted:
        if not ok(source, paths, e):
            print(f"{e}: skipped, no {what}", file=sys.stderr)
    return [e for e in wanted if ok(source, paths, e)]


def context(args):
    from ingest.core.label import Context

    if not args.paths.taxonomy.is_file():
        sys.exit(f"error: no taxonomy at {args.paths.taxonomy}; labeling, review and evaluation need one")
    return Context(args.source, args.paths, load_taxonomy(args.paths.taxonomy))


def cmd_exams(args) -> None:
    for name, src in sources.SOURCES.items():
        p = src.paths(args.data_dir)
        print(f"{name}: {src.title} — {len(src.editions(p))} edition(s) in {p.exam_dir / 'raw'}; "
              f"rights: {src.rights.status} ({src.rights.holder})")


def cmd_validate_taxonomy(args) -> None:
    s = summary(context(args).tax)
    print(f"taxonomy v{s['version']} OK ({', '.join(s['languages'])}): {s['fields']} fields, {s['courses']} courses, "
          f"{s['subjects']} subjects, {s['roots']} with empty requires; "
          f"in each exam's syllabus: {', '.join(f'{e} {n}' for e, n in s['by_exam'].items())}")


def cmd_extract(args) -> None:
    if args.figures_only:
        if args.force or args.llm or args.fix_equations or args.what != "all":
            sys.exit("error: --figures-only takes no other extract options")
        for e in editions(args, args.source, args.paths, "parse"):
            print(f"{e}:", file=sys.stderr)
            args.source.replace_figures(e, args.paths)
        return
    opts = ExtractOptions(
        questions=args.what in ("all", "questions"), answers=args.what in ("all", "answers"),
        force=args.force, llm=args.llm, fix_equations=args.fix_equations, model=args.llm_model,
        api_key=llm.api_key() if (args.llm or args.fix_equations) else None,
    )
    for e in editions(args, args.source, args.paths, "extract"):
        print(f"{e}:", file=sys.stderr)
        args.source.extract(e, args.paths, opts)


def cmd_parse(args) -> None:
    failed = 0
    for e in editions(args, args.source, args.paths, "parse"):
        try:
            exam = args.source.parse(e, args.paths)
        except ParseError as err:
            print(f"{e}: error: {err}", file=sys.stderr)
            failed += 1
            continue
        write_json(args.paths.exam(e), exam)
        info = exam["exam"]
        n_warn = sum(bool(q["warnings"]) for q in exam["questions"])
        print(f"{e}: {info['n_questions']} questions, {info['n_alternatives']} alternatives, "
              f"{n_warn} with warnings -> {args.paths.exam(e)}")
        for w in info["warnings"]:
            print(f"  {w}")
    if failed:
        sys.exit(f"{failed} edition(s) failed")


def cmd_label(args) -> None:
    from ingest.core.label import Labeler, label_edition

    if not args.model:
        sys.exit("error: pass --model or set LABEL_MODEL")
    labeler = Labeler(context(args), args.model, llm.api_key(), vision=args.vision)
    try:
        for e in editions(args, args.source, args.paths, "exam"):
            label_edition(e, labeler, args.force, args.workers)
    finally:
        print(labeler.usage.report(args.model))


def cmd_evaluate(args) -> None:
    from ingest.core.evaluate import evaluate

    for e in editions(args, args.source, args.paths, "labels"):
        gold = args.gold or args.paths.gold(e)
        if not gold.is_file():
            print(f"{e}: no gold file at {gold}; skipped", file=sys.stderr)
            continue
        report, _ = evaluate(args.paths.labels(e), gold)
        print(report)
        if args.out:
            args.out.write_text(report, encoding="utf-8")


def cmd_review(args) -> None:
    from ingest.core.review import write_review

    ctx = context(args)
    for e in editions(args, args.source, args.paths, "exam"):
        path, n = write_review(ctx, e)
        print(f"{e}: {n} question(s) to review -> {path}")


def cmd_set_label(args) -> None:
    from ingest.core.label import LabelError, set_label

    try:
        label = set_label(context(args), args.edition, args.question, args.subject, args.secondary or [],
                          args.confidence, args.note)
    except LabelError as e:
        sys.exit(f"error: {e}")
    print(f"{args.edition} Q{args.question}: {label['subject']} ({label['course']}, {label['field']}) by human")


def cmd_export_batch(args) -> None:
    from ingest.core.label import export_batch

    ctx = context(args)
    for e in editions(args, args.source, args.paths, "exam"):
        print(f"{e}: wrote {export_batch(ctx, e)}")


def cmd_import_labels(args) -> None:
    from ingest.core.label import import_labels

    import_labels(context(args), args.edition, args.file, as_human=args.as_human)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m ingest", description=__doc__)
    ap.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR, help=f"default: {DEFAULT_DATA_DIR}")
    sub = ap.add_subparsers(dest="command", required=True)
    # the exam can be preset with INGEST_EXAM, or left out while only one is registered
    only = os.environ.get("INGEST_EXAM") or (next(iter(sources.SOURCES)) if len(sources.SOURCES) == 1 else None)

    def command(name: str, func, help: str, editions: str | None = "many") -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=help)
        p.add_argument("--exam", default=only, required=only is None, choices=list(sources.SOURCES),
                       help=f"exam family (default: {only})" if only else "exam family")
        if editions == "many":
            g = p.add_mutually_exclusive_group()
            g.add_argument("--edition", "--year", type=parse_editions, action="append",
                           help="edition(s): 2026, 2002-2015, 2004,2010-2012 (repeatable)")
            g.add_argument("--all", action="store_true", help="every edition that has the needed input")
        elif editions == "one":
            p.add_argument("--edition", "--year", required=True)
        p.set_defaults(func=func)
        return p

    sub.add_parser("exams", help="list the registered exam families").set_defaults(func=cmd_exams, exam=None)
    command("validate-taxonomy", cmd_validate_taxonomy, "check data/taxonomy.yaml (shared by all exams)", editions=None)

    p = command("extract", cmd_extract, "source PDFs -> markdown, figures and answer key JSON in raw/<edition>/")
    p.add_argument("--what", choices=["all", "questions", "answers"], default="all")
    p.add_argument("--force", action="store_true", help="redo outputs that already exist (they may hold paid LLM fixes)")
    p.add_argument("--llm", action="store_true", help="transcribe pages with a vision model (scans; POSCOMP/GRE question pages)")
    p.add_argument("--fix-equations", action="store_true", help="rewrite flagged math as LaTeX with a vision model")
    p.add_argument("--llm-model", default=llm.DEFAULT_MODEL, help=f"OpenRouter model (default: {llm.DEFAULT_MODEL})")
    p.add_argument("--figures-only", action="store_true",
                   help="re-place the figures in the existing markdown, keeping its text (and paid LLM fixes); free")

    command("parse", cmd_parse, "extracted files -> exams/<edition>.json")

    p = command("label", cmd_label, "exams/<edition>.json -> labels/<edition>.json via OpenRouter")
    p.add_argument("--model", default=os.environ.get("LABEL_MODEL"), help="OpenRouter model id (or $LABEL_MODEL)")
    p.add_argument("--force", action="store_true", help="re-label everything except human labels")
    p.add_argument("--vision", action="store_true", help="send figures to a vision-capable model")
    p.add_argument("--workers", type=int, default=4, help="parallel requests (default 4)")

    p = command("evaluate", cmd_evaluate, "compare labels/<edition>.json with gold/labels_<edition>.json")
    p.add_argument("--gold", type=Path, help="default: data/<kind>/<exam>/gold/labels_<edition>.json")
    p.add_argument("--out", type=Path, help="also write the report to this file")

    command("review", cmd_review, "write review/<edition>.md")

    p = command("set-label", cmd_set_label, "record a human label correction", editions="one")
    p.add_argument("--question", type=int, required=True)
    p.add_argument("--subject", required=True)
    p.add_argument("--secondary", nargs="*", help="up to 2 secondary subject ids")
    p.add_argument("--confidence", choices=["high", "medium", "low"], default="high")
    p.add_argument("--note")

    command("export-batch", cmd_export_batch, "self-contained file to label in a Claude Code session")
    p = command("import-labels", cmd_import_labels, "import labels produced from export-batch", editions="one")
    p.add_argument("--file", type=Path, required=True)
    p.add_argument("--as-human", action="store_true",
                   help="labels decided by a person (e.g. Anki sub-decks): recorded as labeled_by human")

    args = ap.parse_args(argv)
    if args.exam:
        args.source = sources.get(args.exam)
        args.paths = args.source.paths(args.data_dir)
    try:
        args.func(args)
    except TaxonomyError as e:
        sys.exit(f"error: {e}")
