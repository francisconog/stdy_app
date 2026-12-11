# ingest — exam extraction and labeling pipeline

Turns past exams (PDFs) into structured, labeled questions. Independent of Django: `manage.py import_ingest`
(`content/management/commands/import_ingest.py`) imports `data/<kind>/<exam>/exams/*.json` and `data/<kind>/<exam>/labels/*.json`.

```
python -m ingest exams                                   # registered exam families
python -m ingest extract  --exam poscomp --edition 2002-2015 [--llm] [--fix-equations] [--force]
python -m ingest extract  --exam poscomp --all --figures-only     # free: re-place figures, keep the text
python -m ingest parse    --exam poscomp --all
python -m ingest label    --exam poscomp --edition 2026 --model <openrouter-id> [--vision] [--force]
python -m ingest evaluate --exam poscomp --edition 2026
python -m ingest review   --exam poscomp --edition 2026
python -m ingest set-label --exam poscomp --edition 2026 --question 12 --subject mat.ga.vetores
python -m ingest export-batch --exam poscomp --edition 2026      # a file to label in a Claude Code session
python -m ingest import-labels --exam poscomp --edition 2026 --file <labels.json> [--as-human]
```

`--exam` is required (`exams` lists them); set `INGEST_EXAM=poscomp` to preset it. `--edition` (alias `--year`) takes `2026`,
`2002-2015`, `2004,2010-2012` or literal ids like `2017-tipo1`; editions without the needed input are skipped.

## Pipeline

| step | command | input -> output | LLM? |
|---|---|---|---|
| 1 | `extract` | `raw/<edition>/*.pdf` -> markdown, figures, answer key JSON (same folder) | only with `--llm` / `--fix-equations` |
| 2 | `parse` | extracted files -> `exams/<edition>.json` (format: `model.py`) | no |
| 3 | `label` | exams -> `labels/<edition>.json`, raw replies cached in `cache/labels/` | yes |
| 3b | `export-batch` → label in a Claude Code session → `import-labels` | instead of `label`: `batches/batch_<edition>.md` -> `labels/<edition>.json` (`labeled_by: claude-code`, or `human` with `--as-human`) | no paid LLM |
| 4 | `evaluate` | labels vs `gold/labels_<edition>.json` | no |
| 5 | `review` | -> `review/<edition>.md`; corrections via `set-label` (`labeled_by: human`) | no |

`extract` is slow and may cost money, so it never overwrites existing outputs without `--force`.
`extract --figures-only` (POSCOMP) moves the figure links of existing markdown to where the current code
anchors them, keeping the text and its paid fixes; figures it can't anchor stay where they are.
`parse` is cheap and deterministic: re-run it freely. Labels are joined back to questions by number and
`content_hash`, and human labels are never overwritten.

## Processing an exam

The same sequence works for a new edition of a known exam and for a whole new exam family (once its source
exists, see [Adding an exam family](#adding-an-exam-family)). Every step is incremental: re-running it only
does what is missing, so `--all` is safe and nothing already paid for is redone unless you pass `--force`.

```bash
cd backend
export OPENROUTER_API_KEY=sk-or-...            # extract --llm/--fix-equations and label call OpenRouter

# 0. New exam family only: the shared taxonomy covers it (syllabus phrases / new subjects added)
python -m ingest validate-taxonomy --exam <exam>

# 1. PDFs -> markdown, figures and answer key JSON in raw/<edition>/
python -m ingest extract --exam <exam> --all                     # free run (no LLM): extracts what the text layer allows and says which pages/files need --llm
python -m ingest extract --exam <exam> --all --llm [--fix-equations]

# 2. -> exams/<edition>.json. Read the warnings it prints before labeling
python -m ingest parse --exam <exam> --all

# 3. Label (cached per question; prints tokens and cost at the end)
python -m ingest label --exam <exam> --all --model z-ai/glm-5.3-flash [--vision]

# 4. Optional, if data/exams/<exam>/gold/labels_<edition>.json exists: measure label quality
python -m ingest evaluate --exam <exam> --edition <edition>

# 5. Review doubtful labels and correct them (a corrected label becomes labeled_by: human)
python -m ingest review --exam <exam> --all
python -m ingest set-label --exam <exam> --edition <edition> --question <n> --subject <subject-id>

# 6. Load into the app's database (--dry-run to preview). A brand-new exam needs --owner once (see below)
python manage.py import_ingest --exam <exam> [--owner <username>]
```

Who owns what is imported (only owners, admins and granted users see a deck):

- **A new edition of an exam already in the app** gets the owner of the exam's other editions (when they all
  have the same one) and its board (`board_for`), so nothing is left to set in the admin.
- **A brand-new exam** has no editions to copy an owner from: without `--owner` its editions have none, and only
  admins see them. Pass `--owner <username>` on its first import (e.g. `--owner francisco`); later editions
  then follow it. To fix an import made without it, set the owner on each edition in the admin (Decks).
- **Flashcard decks** are someone's product: the importer never guesses their owner. They belong to whoever
  uploads them (teacher's area or admin), or to `--owner`.
- **Test accounts** see new editions only after `python manage.py grant_access --user <test user> --testing`
  is run again (it skips the grants they already have).

Which LLM options step 1 needs depends on the exam:

| option | what it does | POSCOMP | GRE Mathematics | Anki decks |
|---|---|---|---|---|
| `--llm` | vision transcription of pages (scans, garbled fonts, text layers that lose tables, matrices and symbols) | optional, recommended: every question page of the parsed booklet is transcribed (kept in `raw/<year>/transcripts/<booklet>/`; `extract` re-assembles them for free) instead of reading the text layer; also scanned answer keys (2025) | required: every question page is transcribed | ignored (cards are text) |
| `--fix-equations` | vision rewrite of math in questions flagged as broken, text otherwise kept | only for booklets read from the text layer (no transcriptions) | ignored (transcriptions already have LaTeX) | ignored |
| `--vision` (label) | also sends figures to the labeling model; otherwise their confidence is capped at medium | optional | optional | not needed: no `label` run, subjects come from the sub-decks |

Things to check between steps:

- **After `extract`**: for GRE, the page transcriptions are kept in `raw/<form>/transcripts/page_NN.md`;
  fix a page by hand (or add a missing `[FIGURE: x0, y0, x1, y1]` box) and run `extract` again without
  `--llm` to rebuild for free.
- **A page `extract --llm` couldn't transcribe** (`failed twice`, `no reply twice`) is skipped, and the booklet
  isn't assembled until it exists. `no reply … finish_reason='length'` means the model spent its whole output
  budget (thinking, or repeating itself), not a network error. Run `extract --llm` again **without `--force`**:
  only the missing pages are paid for. If the same page fails again, try another `--llm-model` for that run.
- **After `parse`**: warnings like `3 alternatives; most questions have 5` or `no alternatives found` usually
  mean an extraction problem; fix it before labeling, since a label built on a broken question is wasted.
- **Before a big `label` run** with a new model or prompt: label one edition, `evaluate` it against the gold
  set, then the rest. The cache is keyed by model, prompt and taxonomy version, so changing any of them
  makes earlier replies useless.

## Fixing a figure by hand

The pixels of a figure always come from the PDF, never from a model: a vision model only says where a picture
is (`[FIGURE: …]` boxes), and on POSCOMP a box that mostly covers one of the PDF's embedded images is cropped
to that image exactly. So when a figure is wrong, retrying with another model or prompt rarely helps (and costs
money); one of these does, all free. Check the result in `exams/<edition>.json` and in the app, never in
the PDF viewer: some viewers show pictures that MuPDF, which the pipeline uses, doesn't draw.

| what's wrong | where to fix it | then |
|---|---|---|
| a figure shows the wrong part of the page, or a picture is missing (transcribed pages: POSCOMP with `--llm`, GRE) | the `[FIGURE: x0, y0, x1, y1]` line in `raw/<edition>/transcripts/<booklet>/page_NN.md` (GRE: `raw/<form>/transcripts/page_NN.md`), in thousandths of the page width and height from the top-left corner. POSCOMP: a rough box is enough when it covers an embedded image, and `extract` prints the line to add for an embedded image no box covers (`caderno_2013.pdf p17: 1 embedded image(s) without a figure box; to add them, write [FIGURE: 565, 135, 893, 237] …`) | `extract` without `--llm`, then `parse` |
| a figure sits in the wrong question, or at the very end (glued to the last question's last choice: `no anchor` warning; text-layer booklets) | first `extract --figures-only` (it crops every figure again: move pictures you edited to `fixed_figures/` before); if it still lands wrong, move the `![Figure N (page P)](…)` line in `raw/<edition>/caderno_<edition>.md` by hand (`extract --force` would undo it) | `parse` |
| a figure was never extracted (text-layer booklets: a chart or diagram drawn with lines, not an embedded image, e.g. POSCOMP 2025 Q44) | crop it (a screenshot of the PDF works), save it as `raw/<edition>/fixed_figures/<name>.png` and add `![Figura 5](fixed_figures/<name>.png)` on its own line where it belongs in `raw/<edition>/caderno_<edition>.md` (keep the caption out of the `Figure N (page P)` form, which `--figures-only` treats as its own; `extract --force` would undo it) | `parse` |
| the picture itself needs editing (cleaned up, cropped tighter, redrawn) | save the fixed PNG under the **same file name** in `raw/<edition>/fixed_figures/` (e.g. `fixed_figures/page_04_fig_01.png`); `parse` uses it instead of the extracted one, and `extract` never touches that folder | `parse` |

Adding a figure link to a question's text in the app doesn't work: a question only shows the figures the
import attached to it, so fix where the link is in the Markdown instead. Don't edit the files in `raw/<edition>/caderno_<edition>_images/` or `data/<kind>/<exam>/media/`: `extract` and
`parse` overwrite them. Figure names are numbered per page, so after an `extract` that adds or removes a
figure on that page, check that each file in `fixed_figures/` still matches its figure.

Then load the edition into the app:

```bash
python manage.py import_ingest --exam <exam> --edition <edition>    # reports "figure files copied"
```

and reload the question in the browser: a figure's URL carries a digest of its content (`…png?v=…`), so a
changed picture is fetched again even though browsers cache figures for an hour. A question saved in the app's editor (or the admin) is **locked**: re-imports
skip it, figures included, and report `questions locked (kept)`. Unlock it when the file's version should win
(its edits in the app are then replaced), and don't save it in the editor before importing:

```bash
python manage.py shell -c "from content.models import Question; Question.objects.filter(uid='poscomp-2013-07').update(locked=False)"
```

## Layout

```
data/taxonomy.yaml               ONE taxonomy for all exams: field > course > subject, `requires` DAG,
                                 names in en/pt, official syllabus phrases per exam (see its header)
data/<kind>/<exam>/              one folder per source, under its kind (ExamSource.kind):
                                 exams/ for exam booklets (poscomp, gre_math, custom exams),
                                 flashcards/ for decks (anki_cards, with the uploaded packages/)
  raw/<edition>/                 source PDFs + extracted artifacts + optional exam.yaml overrides
  exams/  labels/  gold/  media/  review/  batches/  cache/
data/materials/  data/schedules/ the teachers' texts and study schedules (samples/ for now; not the pipeline's)

ingest/
  cli.py  paths.py  model.py     commands, data layout, the exam JSON contract (question kinds)
  core/                          exam-agnostic building blocks
    text.py        LaTeX accents, ligatures, bullets, super/subscripts, unreadable-text detection
    layout.py      row-based PDF reading, header-style detection, rendering (older/odd PDFs)
    markitdown.py  MarkItDown backend + super/subscript repair (PDFs it reads well)
    figures.py     embedded images -> PNG, anchored in the text
    equations.py   vision pass rewriting flagged math as LaTeX, with safety checks
    answer_keys.py answer key PDFs -> JSON (row-based pair parsing)
    llm.py         the one OpenRouter client
    clean.py  split.py  assemble.py   markdown with question headers -> exam JSON
    taxonomy.py  label.py  evaluate.py  review.py
  sources/                       one package per exam family
    base.py        the ExamSource interface
    poscomp/       config.py (everything POSCOMP-specific), modern.py (2016+), legacy.py (2002-2015),
                   transcribe.py (page transcription with --llm, checked against the text layer)
    gre_math/      config.py, __init__.py (vision transcription per page, figure boxes, shared passages)
    anki_cards/    config.py, apkg.py (.apkg reading, HTML -> Markdown incl. tables), __init__.py (CERTO/ERRADO cards,
                   justification as explanation, subjects from sub-decks via import-labels --as-human)
```

Exam metadata carries `rights` (`redistributable` / `restricted` / `unknown`, with holder and basis; set per
source in its config, overridable per edition in `exam.yaml`). The app must not share anything that isn't
`redistributable`. Questions may carry `stats` from the answer key (GRE: `p_correct`, % of examinees right)
and an `explanation` (Anki: the card's justification), which `import_ingest` uses as the default explanation.

Anki decks need no LLM at all: `extract` reads the `.apkg`, `parse` builds the questions, and the subjects come
from the sub-decks: `python -m ingest import-labels --exam anki_cards --edition 1 --file
data/flashcards/anki_cards/raw/1/deck_labels.json --as-human` instead of `label`. Colors, highlights and underlines in the
cards are kept, mapped to a small palette the app draws in both themes (`apkg.py`); re-running `extract --force`
and `parse` for `anki_cards` costs nothing.
A card's number follows its Anki note (`card_numbers`, the `numbers` map in `cards.json`): a new version of a
deck keeps each card's number, new cards get new ones, and a dropped card's number is never reused, so
students' progress stays on the right card.

## Adding an exam family

The full runbook (diagnosis, strategy choice, rights, taxonomy, tests, hand-off of the commands to run) is
[backend/docs/adding-an-exam.md](../docs/adding-an-exam.md); in Claude Code, `/add-exam <exam>` loads it.
Summary:

1. **Data.** Create `data/exams/<name>/raw/<edition>/` with the PDFs (a flashcard source: `data/flashcards/`). Extend the shared `data/taxonomy.yaml`:
   add the exam's official phrases under `syllabus: {<name>: [...]}` of the subjects it covers, and new
   courses/subjects (names in every language) for what is missing. Never rename or remove an existing id;
   `validate-taxonomy` and `tests/test_taxonomy.py` check structure and POSCOMP compatibility.
2. **Source.** Create `ingest/sources/<name>/` with a class implementing `ExamSource` (`sources/base.py`):
   - `name`, `title`, `rights` (copyright status), `board` (who writes the exam: a slug of `ingest/boards.py`), `item_type` (`"question"`, the default, or `"flashcard"`
     for decks to recall: it decides how the app schedules them), and a `LabelingContext` (exam description, question
     language, section names, prompt examples, answer-key area aliases);
   - `extract(edition, paths, opts)`: PDFs -> artifacts in `raw/<edition>/`. Reuse the core:
     `markitdown.convert` for clean PDFs, `layout.document_rows` / `find_headers` / `render` for messy ones
     (pass your own header styles and header format), vision transcription per page for scans or dense math (`poscomp/transcribe.py`, `gre_math`; normalize with
     `layout.normalize_transcription`, crop figures with `figures.crop_figure_boxes`),
     `equations.fix_equations` with your question-header regex and crop regions,
     `answer_keys.extract` for answer keys;
   - `parse(edition, paths, media_dir)`: artifacts -> exam dict. If your extraction writes markdown with
     one header line per question and lettered alternatives, `assemble.build_exam` does it all
     (give it a `MarkdownExamConfig`); otherwise build the questions yourself with `model.question(...)`.
3. **Register** it in `sources/__init__.py`.
4. **Tests.** Add a fixture edition to `tests/` (question count, alternatives, answers, figures).
5. **Run** the sequence in [Processing an exam](#processing-an-exam).

Question formats other than single choice (`model.KINDS`): `multiple_select` (GRE), `true_false_items`
with `items` (ANPEC), `numeric` (ANPEC 0-99, GRE numeric entry), `open` (ENADE discursive). Questions that
share a passage get the same `group`. The labeler already handles items and non-letter answers; the
markdown splitter (`split.py`) only knows lettered alternatives, so a source with other formats builds
those questions itself.
