# POSCOMP ingestion and labeling pipeline — instructions for Claude Code

## Goal

Build a standalone Python package (`ingest/`) with a CLI that turns every past POSCOMP exam into structured, labeled questions:

1. Parse each exam's MarkItDown output into individual questions (stem, alternatives, figures).
2. Merge in the answer key (correct answer, annulled flag, any existing field labels).
3. Label each question with one subject from `data/taxonomy.yaml` (plus optional secondary subjects) using an LLM.
4. Measure labeling quality against a reviewed reference set before labeling the other years.

Keep it independent of Django. A later Django management command will just import the output files into SQLite.

## Repository layout

```
data/
  taxonomy.yaml                 # given: field > course > subject, with `requires` DAG
  raw/<year>/
    caderno_<year>.md           # given: MarkItDown output, equations already in LaTeX
    caderno_<year>_images/      # given: figures referenced from the markdown
    gabarito_<year>.json        # given: answer key (format below)
    exam.yaml                   # optional per-year overrides (section ranges, extra noise patterns)
  gold/labels_2026.json         # given: reference labels for 2026 (format = label file below)
  exams/<year>.json             # OUTPUT: parsed questions (deterministic, no labels)
  labels/<year>.json            # OUTPUT: labels (model output + human corrections)
  media/<year>/                 # OUTPUT: copied figures
  cache/labels/                 # OUTPUT: raw LLM responses, keyed by hash
  review/<year>.md              # OUTPUT: review queue for a human
ingest/
  taxonomy.py  clean.py  split.py  answers.py  label.py  evaluate.py  cli.py
tests/
```

Parsed questions and labels live in separate files on purpose: re-running the parser must never wipe labels, and labels are joined back by `uid`.

## Input formats

### Answer key (`gabarito_<year>.json`)

```json
{
  "source": "gabarito_2026.pdf",
  "keys": [
    {"label": "1 - Mestrado/Doutorado",
     "answers": [{"question": 1, "answer": "D", "annulled": false,
                  "field": null, "course": null, "subject": null}, ...]},
    {"label": "2 - Autoavaliação", "answers": [...]}
  ]
}
```

- There can be more than one key. In 2026 both keys are identical.
- `answer` is `null` when `annulled` is true.
- Some older years have `field` filled in. No year has `course` or `subject`.

### Taxonomy (`taxonomy.yaml`)

Three levels: `fields[].courses[].subjects[]`. Every subject has a dotted `id` (`mat.al.autovalores`), `name`, `syllabus` (original syllabus phrases) and `requires` (subject IDs, may cross courses). The order of subjects in a course is the study order. `also_in` marks a syllabus item that appears in several courses but is mapped to one subject.

## Step 1 — Load and validate the taxonomy (`taxonomy.py`)

Load the YAML into an in-memory index: subject id → (field id, course id, name, syllabus, requires). Fail loudly if any of these checks fail:

- every subject id is unique;
- every id in `requires` exists;
- `requires` has no cycles (Kahn's algorithm);
- inside each course, no subject requires a subject listed after it.

Expose `taxonomy_version` (the `version` key) so outputs record which taxonomy they used. Current numbers for sanity checks: 3 fields, 25 courses, 178 subjects, 11 subjects with empty `requires`.

## Step 2 — Clean the markdown (`clean.py`)

The MarkItDown output contains page furniture that must be removed before splitting. Observed in 2026:

| Pattern | Example |
|---|---|
| Exam booklet code | `1091_POSCOMP_NS_DM` (may start with a form feed `\f`) |
| Print timestamp | `      21/08/2026 17:29:30` |
| Exam board line | `Execução: Fundatec` |
| Running header | `EXAME POSCOMP 2026` |
| Section headings | `MATEMÁTICA`, `FUNDAMENTOS DA COMPUTAÇÃO`, `TECNOLOGIA DE COMPUTAÇÃO` |
| Form feeds | `\f` between pages |

Requirements:

- Replace `\f` with `\n`, then drop lines that fully match the noise patterns. Keep the patterns in a list, extendable per year via `exam.yaml` (`noise_patterns:`), because older exams were run by other exam boards and have different headers.
- Section headings must be removed even when they appear in the middle of a question. In 2026, `FUNDAMENTOS DA COMPUTAÇÃO` landed inside Q21, between the stem and the pseudocode.
- Add a noise detector that reports candidates: any non-empty line that repeats on many pages (for example on at least 30% of pages) and is not already a known pattern. Print the candidates; do not delete them automatically.
- Record the line number where each section heading was found. Step 5 uses them as a sanity check.

## Step 3 — Split into questions (`split.py`)

Question headers vary in spacing and bold markup:

```
**QUESTÃO 01** – Assinale ...
QUESTÃO  02  –  Seja ...
```

Split on this pattern (multiline), capturing the number:

```
^\s*\**QUESTÃO\s+(\d{1,2})\**\s*[–-]\s*
```

Checks, all reported as errors for that year:

- numbers are 1..N with no gaps or duplicates;
- N matches the expected count (70 in 2026; read from `exam.yaml`, default 70);
- no question body is empty.

On the 2026 file this pattern finds exactly 70 questions.

## Step 4 — Parse each question (`split.py`)

For each question body:

- **Alternatives.** Find the last run of consecutive lines starting with `A)`, `B)`, `C)`, … in order. Be tolerant of `(A)` and lowercase letters: `^\s*\(?([A-Ea-e])\)\s*`. An alternative can span several lines and can contain inline or block LaTeX; everything until the next letter belongs to the previous alternative. Use the last run so that items like "I.", "II." or "( )" in the stem are never mistaken for alternatives.
- **Alternative count.** 2026 has 4 alternatives (A–D). Older exams have 5 (A–E). Store alternatives as a list, never as fixed fields. Warn if questions within one exam have different counts.
- **Stem.** Everything before the first alternative, with whitespace normalized but line breaks inside code blocks, pseudocode and `$$...$$` blocks preserved.
- **Figures.** Detect `![caption](relative/path.png)`, copy the file to `data/media/<year>/`, and rewrite the path. In 2026 there are five figures, in Q31, Q42 (two), Q56 and Q59.
- **Warnings.** Collect per-question parse warnings (missing alternatives, unexpected count, figure file not found). Known issue that cannot be detected automatically: MarkItDown sometimes reorders lines (in 2026 Q07, the functions appear after the question sentence). Leave that for human review.
- **Hash.** Compute `content_hash = sha256(stem + alternatives)` after normalization. It keys the label cache.

## Step 5 — Assign exam sections and merge the answer key (`answers.py`)

- **Section by number range**, not by heading position. Default ranges: section 1 (Matemática) = questions 1–20, section 2 (Fundamentos da Computação) = 21–50, section 3 (Tecnologia da Computação) = 51–70. Allow overrides in `exam.yaml` (`sections: {1: [1, 20], 2: [21, 50], 3: [51, 70]}`) and print a warning if a heading recorded in Step 2 falls far from its expected range boundary.
- **Answer key.** If there are several keys, compare them. If identical, keep one. If they differ, keep all of them under `answers_by_key` and add a warning.
- **Annulled questions** stay in the output with `annulled: true` and `answer: null`. The app excludes them from scheduling and mock scoring, but they are still labeled. In 2026, Q9 and Q25 are annulled.
- **Existing field labels** from older answer keys are copied as `source_field`. They are used as a check in Step 6, not as ground truth.

### Output: `data/exams/<year>.json`

```json
{
  "exam": {
    "year": 2026,
    "source": "raw/2026/caderno_2026.md",
    "n_questions": 70,
    "n_alternatives": 4,
    "sections": {"1": [1, 20], "2": [21, 50], "3": [51, 70]},
    "parser_version": 1,
    "warnings": []
  },
  "questions": [
    {
      "uid": "2026-01",
      "number": 1,
      "exam_section": 1,
      "stem": "Assinale a alternativa ... $$A = \\begin{bmatrix} 0 & 1 \\\\ 2 & 1 \\end{bmatrix}$$",
      "alternatives": [{"letter": "A", "text": "1."}, {"letter": "B", "text": "0."}],
      "figures": [],
      "answer": "D",
      "annulled": false,
      "source_field": null,
      "content_hash": "…",
      "warnings": []
    }
  ]
}
```

## Step 6 — Label with an LLM (`label.py`)

### Provider

Use the OpenAI-compatible client pointed at OpenRouter (`OPENROUTER_API_KEY`), with the model passed as a CLI flag or `LABEL_MODEL` env var so different models can be compared. Temperature 0. One request per question.

### Prompt

System message (rules):

1. Choose the single subject that best matches **what the question tests**, not the scenario it is wrapped in. Examples from 2026: Q4 is framed as microservices on servers but tests restricted permutations (`mat.comb.inclusao_exclusao`). Q6 is framed as an ML ensemble but tests combinations with constraints (`mat.comb.contagem`).
2. Pick the subject from the whole taxonomy. The exam section is only a hint: questions sometimes sit in a section that differs from their syllabus course. In 2026, Q17 (binary to decimal) is in the math section but its subject is `fund.cd.numeracao`.
3. Add up to 2 secondary subjects only when the question genuinely needs them to be solved.
4. Report confidence as `high`, `medium` or `low`.
5. If no subject fits, still choose the closest one, set confidence `low`, and describe the missing topic in `gap`. (2026 Q12, the centroid of a triangle, is such a case.)
6. Answer with JSON only.

User message:

- The taxonomy as a compact list, one subject per line: `id | course name | subject name | syllabus phrases`. Keep this block identical across requests so provider-side prompt caching can work.
- The question: exam year, number, section name, stem, alternatives, correct answer (it helps identify what is tested), and `[figure omitted]` placeholders where figures are.

Expected response:

```json
{
  "subject": "mat.comb.inclusao_exclusao",
  "secondary_subjects": [],
  "confidence": "high",
  "rationale": "one short sentence",
  "gap": null
}
```

### Validation and retries

- Every subject id must exist in the taxonomy. Derive `course` and `field` from the subject; never take them from the model.
- If the JSON is invalid or an id does not exist, retry once, sending back the error. If it fails again, store `subject: null`, confidence `low`, and put the question in the review queue.
- If `source_field` exists and disagrees with the derived field, keep the model label but lower the confidence to `low` and add a note.
- Questions with figures: by default add a warning and cap confidence at `medium`. Optional `--vision` flag sends the images to a vision-capable model.

### Caching and safety

- Cache raw responses in `data/cache/labels/` under `sha256(content_hash, model, prompt_version, taxonomy_version)`. A re-run only calls the API for questions whose content, model, prompt or taxonomy changed.
- Never overwrite a label whose `labeled_by` is `human`. `--force` re-labels everything else.
- Print token usage and a cost estimate at the end of each run.

### Output: `data/labels/<year>.json`

Same format as `data/gold/labels_2026.json`:

```json
{
  "taxonomy_version": 1,
  "labels": [
    {
      "exam": 2026, "question": 4, "exam_section": 1,
      "answer": "C", "annulled": false,
      "field": "mat", "course": "mat.comb", "subject": "mat.comb.inclusao_exclusao",
      "secondary_subjects": [],
      "confidence": "high",
      "labeled_by": "model:<model-id>",
      "prompt_version": 1,
      "note": null
    }
  ]
}
```

## Step 7 — Evaluate against the reference set (`evaluate.py`)

Run the labeler on 2026 and compare with `data/gold/labels_2026.json`:

- agreement on subject, on course and on field (exact match of the primary label);
- how often the gold primary appears anywhere in the model's primary + secondaries;
- a list of every disagreement showing question number, gold label, model label and the model's rationale.

The gold file is a draft until the user has reviewed it. Only treat its `high`-confidence entries as ground truth, and report the metrics both for all questions and for that subset. Starting targets before labeling other years: field ≥ 95%, course ≥ 90%, subject ≥ 75%. When a target is missed, change the prompt (bump `prompt_version`) or the model, not the gold labels, unless the user confirms the gold label was wrong.

## Step 8 — Review queue

Write `data/review/<year>.md` listing every question that has a `low` or `medium` confidence label, a `gap`, parse warnings, figures, or a disagreement with `source_field`. For each one show the stem (truncated), the alternatives, the answer and the proposed label. When the user corrects a label, set `labeled_by: "human"`.

## CLI

```
python -m ingest validate-taxonomy
python -m ingest parse    --year 2026          # or --all
python -m ingest label    --year 2026 --model <id> [--force] [--vision]
python -m ingest evaluate --year 2026 --gold data/gold/labels_2026.json
python -m ingest review   --year 2026
```

`parse` and `label` must be idempotent, and every command must work on one year or `--all`.

## Optional: label with Claude Code instead of the API

To use the Claude subscription instead of paying per token, add two commands:

- `export-batch --year Y` writes a self-contained file with the rules, the taxonomy list and that year's questions;
- `import-labels --year Y --file batch_Y_labels.json` reads labels produced in a Claude Code session and runs exactly the same validation as Step 6, with `labeled_by: "claude-code"`.

Then evaluate the result the same way as in Step 7.

## Tests (use the 2026 files as fixtures)

- the split finds exactly 70 questions, numbered 1–70;
- every question has 4 alternatives;
- Q21's stem does not contain `FUNDAMENTOS DA COMPUTAÇÃO` and still contains its pseudocode;
- 5 figures are detected (Q31, Q42 ×2, Q56, Q59);
- Q9 and Q25 are `annulled`, and both answer keys are detected as identical;
- taxonomy validation passes, and fails on a fixture with a cycle;
- label validation rejects an unknown subject id and derives course and field correctly.
