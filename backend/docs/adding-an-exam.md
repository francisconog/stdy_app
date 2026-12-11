# Adding a new exam (or set of questions)

Runbook for extending the ingestion pipeline to a new exam family, written for an agent or developer who
starts without context. The user has put the source files in `backend/data/exams/<exam>/`. Follow the steps in
order; stop and ask the user at every **Ask** below.

**Scope: you extend the pipeline; the user runs it.** You write the code (a new source), extend the taxonomy,
add tests and docs, and finish by handing the user the exact commands to run. You do not run the pipeline on
the real data, call paid models, label, or import into the app.

Read first: [ingest/README.md](../ingest/README.md) (pipeline and commands), [code-map.md](code-map.md) (what each
file does), [data-layer.md](data-layer.md) (how questions end up in the app). The three existing sources are the
reference implementations: `ingest/sources/poscomp/` (text PDFs, many layouts, 2002–2026),
`ingest/sources/gre_math/` (vision transcription of math-heavy and scanned pages) and
`ingest/sources/anki_cards/` (non-PDF `.apkg`, subjects from sub-decks).

## What "done" means

- A new source in `ingest/sources/<exam>/`, registered, whose `extract` and `parse` turn the user's files into
  `exams/<edition>.json` in the format of `ingest/model.py`. Verified on a scratch copy of the data (free
  paths) and with stubbed LLM calls (paid paths), with no parse warnings left unexplained.
- The exam's subjects are in the shared `data/taxonomy.yaml`, and `validate-taxonomy` passes.
- Tests for the new source pass, **and all existing tests still pass** (POSCOMP, GRE and Anki outputs unchanged).
- Docs updated (see [step 11](#11-docs)).
- A hand-off message with the commands for the user to run (see [step 10](#10-hand-off-to-the-user)).

## Ground rules

- **Never change what existing exams produce.** Shared code lives in `ingest/core/`; if you change it,
  re-extract POSCOMP/GRE into a scratch copy and diff against the current outputs (see [step 9](#9-tests-and-verification)).
  Prefer adding exam-specific logic to the new source package.
- **Don't run the pipeline on the real data; the user does.** Don't call paid models at all (`extract --llm`,
  `extract --fix-equations`, `label`; no `OPENROUTER_API_KEY` needed), don't write into `backend/data/exams/<exam>/`
  (no extracted markdown, answer keys, `exams/`, `labels/`, `media/`), and don't run `label`, `review` or
  `manage.py import_ingest`. Free development runs go into a **scratch copy** of the data with
  `python -m ingest --data-dir <scratch> ...`; paid paths are tested with a stub instead of the model.
  (`backend/data/taxonomy.yaml` is the exception: extending it is part of the job, see [step 8](#8-taxonomy).)
- **Never touch other exams' data** in `backend/data/` (it may contain paid LLM work or hand corrections).
- **Never rename or remove taxonomy ids**: labels in the database and gold files reference them. Only add.
- **Rights fail closed**: if you can't establish that the material may be redistributed, it's `restricted`
  (copyright notice found) or `unknown`. The app hides anything not `redistributable` from other users.
- **Copyrighted material in git**: `backend/data/` is already git-ignored (only `taxonomy.yaml` and
  `LABELING_PIPELINE.md` are tracked), so nothing new needs ignoring; keep restricted material out of the files
  that are tracked.

## Environment

Run everything from `backend/`. Any of:

- `docker compose exec backend <command>` (the `backend` service has the app and pipeline requirements);
- the devcontainer (`/workspace/backend`);
- a local env with `pip install -r requirements.txt -r requirements-ingest.txt`.

No API key is needed: you never call the models. Set `INGEST_EXAM=<exam>` to avoid repeating `--exam`.

Two command-line tools are involved, and only the first is yours to run:

- `python -m ingest <step>`: the pipeline (`extract`, `parse`, `label`, ...). It reads `data/exams/<exam>/raw/` and
  writes files under `data/exams/<exam>/` (`exams/`, `labels/`, `media/`); it never touches the database.
- `python manage.py import_ingest`: the last step, run by the user. `manage.py` is Django's command-line entry
  point; `runserver` is only one of its commands, and `import_ingest` is this project's own
  (`content/management/commands/import_ingest.py`). It loads the pipeline's files into the app's database:
  `taxonomy.yaml`, then per exam/edition the exam JSON, figures and labels. Re-running it is safe: it upserts by
  stable ids (subject id, question uid), deletes nothing and keeps edits made in the app. Useful flags:
  `--exam`, `--edition`, `--dry-run` (report what would change, save nothing), `--owner <username>` (who owns
  new editions). Until it runs, the new questions exist only as files and the app doesn't show them.
  New editions of an exam already in the app inherit its owner; a **brand-new exam** has none to inherit, so
  its first import needs `--owner` (the hand-off command must include it).

A scratch copy for development runs (outputs land there, never in `backend/data/`):

```bash
SCRATCH=$(mktemp -d)                      # or your session's scratch directory
mkdir -p $SCRATCH/exams/<exam> && cp -r data/exams/<exam>/raw $SCRATCH/exams/<exam>/ && cp data/taxonomy.yaml $SCRATCH/
python -m ingest --data-dir $SCRATCH extract --exam <exam> --all   # free paths only (no --llm)
python -m ingest --data-dir $SCRATCH parse   --exam <exam> --all
```

## 1. Organize the files and ask the basics

Expected layout (one folder per edition: a year, a form, a booklet set):

```
backend/data/exams/<exam>/raw/<edition>/
  <questions>.pdf        # booklet(s)
  <answer key>.pdf       # or .json/.csv if the user has it in another form
  exam.yaml              # optional per-edition overrides (created as needed)
```

If the user dropped files directly in `backend/data/exams/<exam>/`, propose this layout and move them only after
the user agrees (moving the input files is the one change you make inside `backend/data/exams/<exam>/`). `<exam>` is a short lowercase id (`enade_cc`, `anpec`): it becomes the CLI `--exam`, the folder
name, and the prefix of every question uid (`<exam>-<edition>-<NN>`), so it can't change later.

**Ask** (unless obvious from the files):

1. Name/title of the exam, its organizer, and what an edition is (year? form? area?).
2. Language of the questions (`pt`, `en`, ...).
3. Rights: where the files came from, any license or permission the user knows of.
4. Anything special: several booklets per edition, multiple answer keys, question formats other than
   single choice, parts that should be skipped.
5. Which app account will own it (`--owner` on its first import; e.g. `francisco` for the user's own exams).
   A brand-new exam has no owner to inherit, and an edition without one is seen only by admins.

## 2. Diagnose the PDFs (free)

Find out what kind of PDF each file is before choosing how to extract it. A quick probe:

```python
import pymupdf, glob
for f in sorted(glob.glob("data/exams/<exam>/raw/*/*.pdf")):
    d = pymupdf.open(f); t = "".join(p.get_text() for p in d)
    imgs = sum(len(p.get_images()) for p in d)
    print(f, "pages", len(d), "chars", len(t), "images", imgs, "chars/page", len(t) // max(len(d), 1))
```

Then look at samples: `page.get_text()` for a few pages, and render pages to PNG
(`page.get_pixmap(dpi=60).save(...)`) to see the layout. Check:

| question | how to tell | consequence |
|---|---|---|
| Is there a text layer? | ~0 chars/page, full-page images | scan: vision transcription (`--llm`) |
| Is the text readable? | control characters / private-use glyphs (`ingest.core.text.unreadable`) | custom font encoding: vision transcription |
| Is the math trustworthy? | Symbol-font glyphs read as letters (`p` for π, `Ú` for ∫), exponents/limits on separate lines | GRE-style: transcribe everything; or text + `--fix-equations` if math is rare |
| Words glued or one per line? | `ConfiraabaixoSeunome` / one word per line | layout extractor (`core/layout.py`), not MarkItDown |
| LaTeX-made PDF? | split accents `fun¸c˜ao` | `core/text.fix_text` (applied by the layout extractor) |
| How are questions numbered? | `1.`, `1)`, `QUESTÃO 1`, a bare `1`, `▬ QUESTÃO 01 ▬` | header regex / `HEADER_STYLES` |
| How are choices written? | `(A)`, `A)`, `a)`, several on one line, letter alone on a line | layout handles these; check `split_inline_alternatives` |
| Question formats? | multiple answers, true/false items, numeric answers, open questions | see [step 6](#6-question-formats-other-than-single-choice) |
| Shared passages? | "Questions 28–30 refer to..." | set `group` (GRE: `attach_shared_passages`) |
| Figures? | raster images vs vector drawings vs part of a scan | raster: `core/figures.insert_pdf_figures`; otherwise vision boxes (`crop_figure_boxes`) |
| Page furniture? | running headers, page numbers, "GO ON TO THE NEXT PAGE", scratch pages | noise patterns / `drop_furniture` / page selection |
| Answer key layout? | rows of `N  X`, grids, transposed grids, several keys, extra columns (stats, area) | `core/answer_keys` or a custom row parser (GRE) |

Report the findings to the user in a short table before writing code.

## 3. Choose the extraction strategy

| PDF kind | strategy | reference |
|---|---|---|
| Clean single-column text, little math | MarkItDown: `core/markitdown.convert` (+ `--fix-equations`) | `poscomp/modern.py` |
| Text layer OK but messy (glued words, LaTeX accents, varied numbering, columns) | layout extractor: `layout.document_rows` → `find_headers` → `render` with your header styles and format | `poscomp/legacy.py` |
| Scanned, garbled fonts, or math everywhere | vision transcription per page, stored per page in `raw/<edition>/transcripts/`, figures cropped from model-reported boxes | `gre_math/__init__.py` |
| Some booklets unreadable, or text layers that lose tables, matrices and symbols | the text-layer extractor by default, page transcription with `--llm` (per booklet, stored per page) | `poscomp/transcribe.py` |

Prefer the cheapest strategy that gives correct text. Text-layer extraction is free and exact when the PDF is
good; vision transcription costs one call per page but is the only reliable option for scans and dense math.

## 4. Implement the source

Create `ingest/sources/<exam>/` (copy the structure of the closest reference):

- **`config.py`**: everything specific to this exam.
  - `NAME` (= `<exam>`), `TITLE`, `N_QUESTIONS`, `SECTIONS` (`{section: [first, last]}`; one section if the
    exam has none).
  - Question header regex (group 1 = number), noise patterns, header styles, transcription prompt: whatever
    the strategy needs.
  - `RIGHTS = Rights(status=..., holder=..., basis=..., notice=..., url=...)`; see [step 7](#7-rights).
  - `LABELING = LabelingContext(description=..., language=..., section_names=..., scenario_example=...,
    section_example=..., field_aliases=...)`. The examples are optional; add them once you see real
    questions whose framing differs from what they test.
- **`__init__.py`**: a class implementing `ExamSource` (`sources/base.py`):
  - `name`, `title`, `labeling`, `rights` from config; `board = "<slug>"` for who writes the exam (add it to `ingest/boards.py` if it's new: FGV,
    Cebraspe, ...); `item_type = "flashcard"` for decks of cards to recall
    (scheduled one by one, like Anki), left at the default `"question"` for exam questions (scheduled per subject);
  - `can_extract(edition, paths)`: the edition has source files;
  - `extract(edition, paths, opts)`: write markdown (+ figures) and the answer key JSON into
    `raw/<edition>/`; honour `opts.questions`, `opts.answers`, `opts.force` (skip existing outputs),
    `opts.llm`, `opts.fix_equations` (print a note if it doesn't apply), `opts.model`, `opts.api_key`;
  - `can_parse(edition, paths)` and `parse(edition, paths, media_dir)`: if the extracted markdown has one
    header line per question and lettered choices, call `assemble.build_exam` with a `MarkdownExamConfig`
    and `rights=self.rights_for(edition, paths)`; otherwise build question dicts with `model.question(...)`.
- **Register** the class in `ingest/sources/__init__.py` (`SOURCES`).

Check: `python -m ingest exams` lists it; `python -m ingest --data-dir $SCRATCH extract --exam <exam> --all`
(no `--llm`) runs on the scratch copy and reports what still needs the LLM.

## 5. Answer keys

Output format (one JSON per answer key PDF, in `raw/<edition>/`), documented in `core/answer_keys.py`:

```json
{"source": "<file>.pdf", "keys": [{"label": "...", "answers": [
  {"question": 1, "answer": "B", "annulled": false, "field": null, "course": null, "subject": null,
   "stats": {"p_correct": 84}}]}]}
```

- Try `answer_keys.extract(pdf)` first (row-based pairs; handles grids, transposed grids, several keys).
- If the key has extra columns or an unusual layout, write a row parser in the source (GRE: `KEY_TRIPLE`).
- Optional per-question data goes in `stats` (copied into the question); an area/topic column goes in `field`.
- Annulled questions: `annulled: true`, `answer: null`.
- **Never write an empty key** (scanned pages without `--llm`): print a message and write nothing.
- Several keys that differ (exam types): `exam.yaml` `answer_key: <label>` picks one; identical keys are merged.

## 6. Question formats other than single choice

`model.KINDS`: `multiple_select` (answer: list of letters), `true_false_items` (answer: list of booleans,
statements in `items`), `numeric` (answer: number), `open` (answer: null or reference text). The markdown
splitter (`core/split.py`) only knows lettered choices, so build these questions yourself in `parse()` with
`model.question(kind=..., items=..., answer=...)`. Grading (`study/services.grade`) already supports all kinds;
the frontend currently answers `single_choice` only, so tell the user which kinds appear.

Shared passages: give the questions that share a context the same `group` id and repeat the passage at the
start of each statement (so each question stands alone). See `gre_math.attach_shared_passages`.

## 7. Rights

Research before choosing; record what you found in `basis` (it is shown to whoever reviews it later):

- Look for a copyright notice in the PDFs and for terms on the publisher's site.
- `redistributable` only with evidence (public-domain statement, open license, explicit permission).
- A copyright notice or "for personal use" terms → `restricted` (store the notice verbatim in `notice`).
- Nothing found → `unknown`. Explain in `basis` what you checked.

Per-edition exceptions go in `exam.yaml` (`rights: {status: ..., basis: ...}`).

## 8. Taxonomy

The taxonomy is shared by all exams (`data/taxonomy.yaml`; schema and rules in its header comment).

1. Get the exam's official syllabus or content outline (cite the URL in the header comment list).
2. For each existing subject the exam covers, add the exam's official phrases:
   `syllabus: {<exam>: [phrase, ...]}` (in the exam's own language).
3. For topics with no subject, add subjects to an existing course or new courses. Each needs a stable id
   (`<field>.<course>.<subject>`, Portuguese-style abbreviations as in the existing ids), `name: {en, pt}`,
   `syllabus`, and `requires` (prerequisites; must stay acyclic, and a subject can only require subjects
   listed before it in the same course).
4. `python -m ingest validate-taxonomy --exam <exam>` must pass. Bump `version` if you changed existing entries' meaning
   (adding subjects alone doesn't need it).
5. Add to `tests/test_taxonomy.py`: the expected counts, and a test that every item of the exam's outline maps
   to at least one subject (like `test_every_gre_outline_item_is_covered`).

The labeling prompt picks up new subjects automatically. Changing the taxonomy invalidates the label cache
(the cache key includes the taxonomy version), which is expected.

## 9. Tests and verification

Add `tests/test_<exam>.py` using one real edition as fixture:

- question count and numbering, alternatives per question, a few known answers from the key;
- figures detected where expected; shared passages grouped; annulled questions;
- answer key parsing (count, known values, stats);
- for vision paths, monkeypatch `ingest.core.llm.vision` with a stub (see `tests/test_gre_math.py`) so tests
  never call the API; the stub returns text in the shape the real prompt asks for (headers, `(A)` choices,
  LaTeX, `[FIGURE: ...]` boxes) so the assembly and parsing code is exercised;
- the edition's files are in `backend/data/`, which isn't in git: mark each test that reads them with
  `needs_data("<exam>/raw/<edition>")`, or call `require_data(...)` in the fixture that loads them
  (`tests/local_data.py`), so CI skips them instead of failing.

On the scratch copy, run the free paths for **every** edition (`extract` without `--llm`, then `parse`) and
read every warning: wrong question counts, `no alternatives found`, missing answers. Fix the source until the
remaining warnings are real problems in the material, and list those in the hand-off. For editions that need
the LLM, `extract` without `--llm` reports what it would send: use those numbers in the hand-off.

Then:

```bash
python -m pytest                     # everything must pass
```

If you touched `ingest/core/`, prove existing outputs didn't change: copy the POSCOMP/GRE source PDFs into a
scratch data dir, run `python -m ingest --data-dir <scratch> extract --exam poscomp --all` (no LLM), and
`cmp` the generated `caderno_*.md` / answer key JSON against fresh outputs from the code before your change.
`parse` changes are covered by comparing `exams/*.json` before/after.

## 10. Hand off to the user

Finish with a message the user can act on directly: the commands to run, in order, with the flags this exam
needs and what each paid step will cost, then what to check. Fill in the template:

````markdown
## <Title>: ready to run

Editions: <list>. Rights: <status> (<one-line basis>).

```bash
cd backend
export OPENROUTER_API_KEY=...                          # only for the LLM steps
python -m ingest validate-taxonomy --exam <exam>
python -m ingest extract --exam <exam> --all [--llm] [--fix-equations]   # <why these flags>
python -m ingest parse   --exam <exam> --all          # expected warnings: <list, or "none">
python -m ingest label   --exam <exam> --all --model z-ai/glm-5.3-flash
python -m ingest review  --exam <exam> --all          # writes data/exams/<exam>/review/<edition>.md
python manage.py import_ingest --exam <exam> --owner <username>   # into the app's database (--dry-run to preview)
python manage.py grant_access --user teste --exam <exam> --testing  # optional: let the test account see it
```

- `--owner` is needed on this first import only: later editions inherit the owner. Without it the editions
  have no owner and only admins see them (fix: set the owner per edition in the admin, Decks).

- `extract --llm` sends <N> pages (<which>) to the vision model; `--fix-equations` sends <M> questions.
- `label` sends <K> questions.
- Check after parse: <specific things, e.g. figures in Q12, the shared passage of Q28–30>.
- Known limitations: <question kinds the app can't answer yet, figures that need manual crops, ...>.
````

Mention anything you could only test with a stub (e.g. vision transcription quality), so the user knows to
look at the real output: for transcribed pages, they can correct `raw/<edition>/transcripts/page_NN.md` by
hand and re-run `extract` without `--llm` to rebuild for free.

## 11. Docs

Update in the same change:

- `ingest/README.md`: layout list (new source) and the "Which LLM options step 1 needs" table (new column).
- `backend/docs/code-map.md`: rows for the new source files and tests.
- `backend/docs/data-layer.md`: only if the data model changed.
- This runbook: any lesson that would have saved time (add it below).

## Lessons from POSCOMP, GRE and Anki

- **Vision models invent pages.** On POSCOMP 2013, `glm-5.3-flash` returned 3 of 24 pages as plausible
  questions that aren't there, under other numbers (the duplicates/gaps error of `parse`). When the PDF has a
  text layer, check each reply against it (`poscomp/transcribe.check`: question numbers, word overlap both ways;
  real pages score 0.85+, invented ones under 0.4) and retry with the text layer as a reference.
- **Models box small pictures badly**: a grid of pictured choices (2013 Q7) came back with boxes missing or
  under the wrong letter with every model tried. Take what the PDF knows exactly instead (embedded images, the
  `a)` labels beside them) and use model boxes only to say where a picture goes.
- **Pictures MuPDF doesn't draw**: some PDFs paint an image under an empty clipping path (POSCOMP 2013 Q7's
  choices A and D, the Q44 circuit, a 2014 code listing). Other viewers show it; MuPDF renders a blank box, so
  the crop was blank and the vision model never saw the picture (and "missed" it). Render pages and crops with
  `core/figures.pixmap`, which draws such images again, never `page.get_pixmap` directly.
- **Fixing figures by hand** has one durable place per kind of fix (boxes in the stored transcripts, links in
  the Markdown, edited pictures in `raw/<edition>/fixed_figures/`): see "Fixing a figure by hand" in
  `ingest/README.md`. Point users there instead of editing the crops in `*_images/` or `media/`.
- **MarkItDown** drops embedded images and splits super/subscripts onto separate lines; figures and scripts are
  repaired from the PDF spans (`core/markitdown.py`). For messy layouts use the layout extractor instead.
- **Figures that find no anchor** are appended at the end of the Markdown, so the parser glues them to the last
  question's last choice: check the `no anchor` warnings of `extract`. Pass your question-header regex to
  `insert_pdf_figures` (`question=`) so a figure never lands in the next question. What still can't be placed:
  cover logos (fine) and image-only choices (`a) b) c)` under the pictures). After improving the placement,
  `extract --figures-only` moves the figures of already-extracted markdown without redoing (paid) text fixes;
  implement `replace_figures` in your source to support it.
- **Duplicated text** from fake-bold rendering or overlapping chunks (`Quesstão`) is removed in `page_rows`.
- **Symbol-font math** is silently wrong as text (`3p` = 3π): don't trust it; transcribe.
- **Choice markers inside LaTeX** (`(a, b, c)`) must not split alternatives: `split_inline_alternatives` skips
  `$...$` spans.
- **Shared passages** end up glued to the previous question's last choice unless moved explicitly.
- **Answer keys** come in many layouts; one pattern per visual row covers most; transposed grids need
  `untranspose`. Scanned keys need `--llm`; empty keys must not be written.
- **Scratch-work pages** in test books: skip them in page selection (saves vision calls).
- **Figures from scans** can only be cropped with model-reported boxes; unusable boxes fall back to the whole
  page so nothing is lost.
- **Several booklets per edition** (POSCOMP 2002/2003): merge in order, with per-booklet figure prefixes.
- **Not every source is a PDF** (Anki `.apkg`, `sources/anki_cards/`): the steps stay the same (extract to an
  artifact in `raw/<edition>/`, parse it), the PDF diagnosis doesn't apply. When the material already says which
  subject each question belongs to (sub-decks), write the labels in the `import-labels` format during extract and
  hand off `import-labels --as-human` instead of a paid `label` run. True/false cards become single choice
  Certo/Errado so the app can answer them without frontend changes.
- **Anki HTML** has emphasis split across tags (`</i><b><i>`), bold spanning `<br>`, and spaces inside `<b>`;
  Markdown needs them merged, closed per line and moved outside the markers (`anki_cards/apkg.py`). Media names
  may contain spaces and decomposed accents: rename them to ASCII before linking.
- **Tables with several lines per cell** (Anki "quadros"): GFM cells are one line and the frontend renders no raw
  HTML (`<br>` would also turn POSCOMP's `a<b` into a tag), so the lines are joined with U+2028, which the
  frontend's table cells turn into `<br>`; keep a space on both sides so `**a:**` can still close. Tables without
  a header row get an empty one (hidden by the frontend); 1-column tables are boxes around a note: quotes.
- **A brand-new exam has no owner to inherit**: hand off `import_ingest --owner <username>`, or its editions
  are seen only by admins. New editions of known exams inherit the owner and the board automatically.
- **Section order** may differ from the default (POSCOMP 2008): `sections` in `exam.yaml`; headings found in
  the text are checked against the ranges and reported.
