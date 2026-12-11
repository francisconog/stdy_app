# Data layer

Postgres 17 (Docker, `docker-compose.yml`); SQLite works too when `DATABASE_URL` is unset. The schema is
defined by Django models in five apps, `accounts` (users), `content` (shared content), `study`
(per-user study data), `brands` (teachers' looks and hosts) and `audit` (security events), plus Django's built-in
apps. Content tables are filled by
`python manage.py import_ingest` from the ingest pipeline's files (`backend/data/`); study tables are written
only through `study/services.py` (and `reset_study_data` erases one user's).

Row counts below are from the current import (POSCOMP 2002–2026 and five GRE Mathematics forms).

## Overview

```mermaid
erDiagram
    content_field ||--o{ content_course : "has"
    content_course ||--o{ content_subject : "has"
    content_subject }o--o{ content_subject : "requires (content_subject_requires)"
    content_examboard |o--o{ content_exam : "writes"
    content_examboard |o--o{ content_examedition : "board when it differs"
    content_exam ||--o{ content_examedition : "has"
    content_examedition ||--o{ content_deckversion : "versions"
    accounts_user ||--o{ content_accessgrant : "student"
    content_examedition |o--o{ content_accessgrant : "one deck"
    accounts_user |o--o{ content_accessgrant : "catalog (teacher)"
    brands_brand ||--o{ content_examedition : "lists"
    brands_brand }o--o{ accounts_user : "owners (brands_brand_owners)"
    content_examedition ||--o{ content_question : "has"
    content_question ||--o{ content_figure : "has"
    content_question ||--o| content_label : "labeled by"
    content_label }o--o| content_subject : "subject"
    content_label }o--o{ content_subject : "secondary (content_label_secondary_subjects)"
    accounts_user }o--o{ auth_group : "member of"
    accounts_user ||--o| study_fsrsprofile : "FSRS settings"
    accounts_user ||--o{ study_attempt : "answers"
    content_question ||--o{ study_attempt : "answered in"
    study_studysession ||--o{ study_attempt : "groups"
    content_examedition |o--o{ study_studysession : "mock exam"
    accounts_user ||--o{ study_questionrecord : "per question"
    content_question ||--o{ study_questionrecord : ""
    accounts_user ||--o{ study_card : "per subject or flashcard"
    content_subject ||--o{ study_card : "questions"
    content_question ||--o{ study_card : "flashcards"
    study_card ||--o{ study_reviewlog : "reviews"
    study_attempt ||--o| study_reviewlog : "triggered"
    accounts_user ||--o| accounts_profile : "profile"
    accounts_user ||--o{ accounts_education : "education"
    accounts_user ||--o{ accounts_targetexam : "preparing for"
    content_exam |o--o{ accounts_targetexam : "linked"
    accounts_user ||--o{ materials_material : "owns"
    materials_material ||--o{ materials_materialversion : "versions"
    materials_material |o--o| materials_materialversion : "current"
    materials_materialversion ||--o{ materials_chapter : "has"
    materials_materialversion ||--o{ materials_materialimage : "pictures"
    accounts_user ||--o{ materials_readingposition : "reading"
    materials_material ||--o{ materials_readingposition : ""
```

`audit_event` has no foreign keys (it keeps the username and ids as values), so it isn't drawn.

| table | rows | stores |
|---|---|---|
| **Taxonomy** | | |
| `content_field` | 3 | Top level of the taxonomy: mat, fund, tec |
| `content_course` | 34 | Courses inside a field (Linear Algebra, Real Analysis, ...) |
| `content_subject` | 213 | Subjects: the unit questions are labeled with and users study |
| `content_subject_requires` | 263 | Prerequisite edges between subjects (a DAG) |
| **Exams** | | |
| `content_examboard` | 3 | Exam boards ("bancas"): SBC, Fundatec, ETS, FGV, Cebraspe, ... |
| `content_exam` | 3 | Exam families (POSCOMP, GRE Mathematics) and flashcard decks (Anki), with their item type |
| `content_examedition` | 28 | One sitting of an exam (a POSCOMP year, a GRE form) or one flashcard deck: license, owner, brand, status |
| `content_accessgrant` | per user | A student's access to a teacher's catalog at a level, or to one deck (given by an admin or the teacher) |
| `content_deckversion` | per deck | Each upload of a deck's `.apkg`: a preview waiting to be applied, or an applied version (the deck's history) |
| `content_question` | 1870 | Questions: statement, alternatives, answer, license override |
| `content_figure` | 247 | Figure image files used by questions |
| `content_label` | 1860 | The subject each question tests (one label per question) |
| `content_label_secondary_subjects` | 750 | Extra subjects a question also needs |
| **Brands** | | |
| `brands_brand` | per teacher | A teacher's look and host name: name, logo, palette; which decks its host lists |
| `brands_brand_owners` | – | The teachers of each brand |
| **Materials** | | |
| `materials_material` | per teacher | A text a teacher wrote in Word: owner, title, status, license, the version students read |
| `materials_materialversion` | per material | Each upload of its `.docx`: a preview waiting to be applied, or an applied version (the history) |
| `materials_chapter` | per version | A chapter (a Heading 1 and what follows): title, Markdown text, words, sections |
| `materials_materialimage` | per version | The pictures a version's chapters show |
| `materials_readingposition` | per user | Where a user stopped in a material: a chapter and how far into it |
| **Study (per user)** | | |
| `study_fsrsprofile` | per user | FSRS settings: parameters, desired retention, maximum interval |
| `study_studysession` | per user | A sitting (review session, mock exam, practice run) grouping attempts |
| `study_attempt` | per user | Every answer to every question (append-only history in the app) |
| `study_questionrecord` | per user | Summary per user × question: times seen/correct, last seen, flag, repeat queue, own explanation |
| `study_card` | per user | FSRS memory state per user × subject (exam questions) or × flashcard (what is scheduled) |
| `study_reviewlog` | per user | Every FSRS review of a card, subject or flashcard (append-only in the app) |
| **Security events** | | |
| `audit_event` | kept six months | Logins and failures, refused attempts, account and role changes, set-password links sent, access given or revoked, uploads, who downloaded a material's PDF, brand changes, alerts sent |
| **Users** | | |
| `accounts_user` | – | Users (custom model; all per-user data points here). E-mail unique ignoring case, when set |
| `accounts_profile` | per user | Personal information, address, goals, time zone (all optional) |
| `accounts_education` | per user | Education entries (formação), in the user's order |
| `accounts_targetexam` | per user | Exams the user is preparing for, with dates |
| `accounts_user_groups`, `accounts_user_user_permissions` | – | Django auth links (unused for now) |
| **Django internals** | | |
| `auth_group`, `auth_group_permissions`, `auth_permission` | 4 perms per model | Django permission system |
| `django_session` | – | Login sessions (session-cookie auth) |
| `django_admin_log` | – | History of changes made in the admin |
| `django_content_type`, `django_migrations` | – | Model registry, applied migrations |

Mastery has no table: it is computed from `study_attempt` and `study_card`
(`study.services.mastery`); a cached table can be added if that gets slow.

## Taxonomy

The shared taxonomy from `backend/data/taxonomy.yaml`: field > course > subject. Ids are stable strings
(`mat.al.autovalores`) that labels and future user data reference, so they are primary keys.

### `content_field`

| column | type | notes |
|---|---|---|
| `id` | varchar PK | `mat`, `fund`, `tec` |
| `names` | json | `{"en": "Mathematics", "pt": "Matemática"}` |
| `position` | int | Order in the taxonomy file |
| `exam_section` | smallint, null | POSCOMP block where the field usually appears (1–3) |

### `content_course`

| column | type | notes |
|---|---|---|
| `id` | varchar PK | `mat.al` |
| `field_id` | FK → `content_field` | PROTECT: a field with courses can't be deleted |
| `names` | json | per language |
| `position` | int | Order in the taxonomy file |
| `note` | text | Editorial note (e.g. how it overlaps another course) |

### `content_subject`

| column | type | notes |
|---|---|---|
| `id` | varchar PK | `mat.al.autovalores` |
| `course_id` | FK → `content_course` | PROTECT |
| `names` | json | per language |
| `position` | int | Order in the file = suggested study order inside its course |
| `syllabus` | json | Official syllabus phrases per exam, in that exam's language: `{"poscomp": [...], "gre_math": [...]}`. A key means the exam covers the subject |
| `also_in` | json | Course ids where the same syllabus item also appears |

### `content_subject_requires`

Many-to-many `Subject.requires`: row (`from_subject_id`, `to_subject_id`) means *from* requires *to*.
The graph is acyclic (checked when the taxonomy is loaded). Reverse access: `subject.required_by`.

## Exams and questions

### `content_examboard`

| column | type | notes |
|---|---|---|
| `slug` | varchar PK | `sbc`, `fundatec`, `ets`, `fgv`, `cebraspe` |
| `name` | varchar | Short name shown in the app: `SBC`, `FGV` |
| `full_name`, `url` | varchar | `Fundação Getulio Vargas`, its website |

Created by the importer from `ingest/boards.py` (add public-exam boards there), or in the admin.

### `content_exam`

| column | type | notes |
|---|---|---|
| `slug` | varchar PK | `poscomp`, `gre_math` (same as the ingest source name and `data/<kind>/<exam>/`) |
| `title` | varchar | `POSCOMP`, `GRE Mathematics` |
| `language` | varchar | Language of the questions (`pt`, `en`); taxonomy names are shown in it |
| `board_id` | FK → `content_examboard`, null | Who writes the exam (PROTECT): set by the importer from `ExamSource.board` (POSCOMP: SBC, GRE: ETS) unless changed in the admin |
| `item_type` | varchar | `question` or `flashcard`: decides how its items are scheduled (below). Declared by the ingest source (`ExamSource.item_type`; Anki decks are flashcards), set by the importer, never a user setting |

### `content_examedition`

| column | type | notes |
|---|---|---|
| `id` | bigint PK | |
| `exam_id` | FK → `content_exam` | PROTECT |
| `edition` | varchar | `2026`, `GR0568`, `criminologia`; unique together with `exam_id` |
| `title` | varchar | Display name of a deck ("Criminologia"): the Anki deck's name on import (`edition_title`, without the author's handle, title-cased if all capitals) unless one was set in the admin or at upload; empty for exam editions |
| `owner_id` | FK → `accounts_user`, null | The content owner (PROTECT); empty = the platform (admins). A newly imported edition gets `import_ingest --owner`, else, for exam questions, the owner of the exam's other editions (if they all have the same one); uploaded decks belong to their uploader |
| `brand_id` | FK → `brands_brand`, null | SET NULL; the brand whose host lists this deck. Filled when the deck is created from its owner's brand (when they have exactly one), and when a teacher joins a brand that becomes their only one (their decks without a brand join it, `brands/signals.py`); empty: listed on the platform's own host only. Not an access rule |
| `status` | varchar | `draft` (its owner and admins only until first published; after that, a deck being revised: students with access keep it, marked "being revised", `in_revision`), `published` (the default), `archived` (students with the deck's own grant keep it, and catalog subscribers who answered one of its cards; it reaches no new subscriber, and owners can't give it as one deck) |
| `published_at` | timestamp, null | First time the deck left draft (set by `save()`, never cleared): from then on, students with access are never cut off (`open_to_students`) |
| `board_id` | FK → `content_examboard`, null | Only when it differs from the exam's (the board changed that year: `ExamSource.board_for`, e.g. POSCOMP 2016+ Fundatec); owners may set it on their decks. The effective board is this, else the exam's |
| `year` | smallint, null | Null for editions without a year (GRE forms) |
| `license` | varchar | Default license of its questions (see [Licensing](#licensing-and-visibility)) |
| `rights` | json | Copyright metadata from ingest: `{"status", "holder", "basis", "notice", "url"}` |
| `source` | varchar | Ingest file the questions came from (`raw/2026/caderno_2026.md`) |
| `n_questions`, `n_alternatives` | smallint | As parsed |
| `sections` | json | Exam section → question range: `{"1": [1, 20], ...}` |
| `parser_version` | smallint, null | Ingest parser version |
| `warnings` | json | Parse warnings for the whole edition |
| `imported_at` | timestamp | Last save of the row (`auto_now`): an import, but also a rename or a status change |

### `content_question`

| column | type | notes |
|---|---|---|
| `id` | bigint PK | |
| `uid` | varchar unique | `poscomp-2026-01`: stable id from ingest, used by the importer |
| `edition_id` | FK → `content_examedition` | CASCADE; (`edition_id`, `number`) is unique |
| `number` | smallint | Number in the exam |
| `kind` | varchar | `single_choice` (all current questions), `multiple_select`, `true_false_items`, `numeric`, `open` |
| `group` | varchar | Shared-passage id: questions with the same value share a context (e.g. `GR8767-q28-30`); empty otherwise |
| `exam_section` | smallint, null | Section of the exam it appears in |
| `stem` | text | Markdown with LaTeX (`$...$`, `$$...$$`); figures as `![caption](media/<edition>/x.png)` |
| `alternatives` | json | `[{"letter": "A", "text": "markdown"}, ...]` |
| `items` | json | For `true_false_items`: `[{"label": "0", "text": "..."}]`; `[]` otherwise |
| `answer` | json, null | Shape by kind: `"D"`, `["A", "C"]`, `[true, false]`, `42`; null when annulled |
| `annulled` | bool | Annulled by the exam board: still listed and opened when browsing, never served in study sessions, excluded from scoring |
| `source_field` | varchar | Area as printed in the answer key (old POSCOMP keys), if any |
| `stats` | json, null | From the answer key, e.g. GRE `{"p_correct": 84}` (% of examinees right) |
| `explanation` | text | Default explanation (Markdown + LaTeX) by the deck's owner or an admin (`can_edit_explanation`). Written in the app, or imported when the source has one (Anki: the card's justification); the importer never replaces one saved in the app (`explanation_updated_by_id` set), except a new version of the deck uploaded by its owner, which replaces it |
| `explanation_updated_at`, `explanation_updated_by_id` | timestamp / FK → user, null | Last edit of the default explanation |
| `answers_by_key` | json, null | When an edition has several different answer keys: `{"TIPO 1": "B", ...}` |
| `content_hash` | varchar | sha256 of stem + alternatives; tells when a label is stale |
| `warnings` | json | Parse warnings for this question |
| `license` | varchar, null | Overrides the edition's license for this question |
| `locked` | bool | Edited in the admin or in the app ("Edit question": the deck's owner or an admin): re-imports leave its content alone, except a new version of the deck uploaded by its owner, which replaces it and unlocks it |
| `removed` | bool | A new version of the deck dropped this card: hidden from everyone (`visible_to`), its study history kept; back if a later version has it again |
| `answer_changed_at` | timestamp, null | When a new version of the deck changed its answer (or annulment): every student's `study_card` for it started over then; shown to students as "answer updated" |
| `updated_at` | timestamp | |

### `content_figure`

| column | type | notes |
|---|---|---|
| `id` | bigint PK | |
| `question_id` | FK → `content_question` | CASCADE |
| `ref` | varchar | Path as written in the question markdown (`media/2026/page_08_fig_001.png`); unique per question |
| `file` | varchar (file path) | Stored file, under `MEDIA_ROOT/questions/<exam>/<edition>/` |
| `caption` | varchar | |
| `position` | smallint | Order in the question |
| `digest` | varchar(16) | Start of the file's SHA-256, set on import; added to the URL as `?v=` so browsers fetch a changed figure |

The question markdown keeps `ref`; the API maps it to `figure.url` (`file.url?v=<digest>`) when serving a question.

### `content_label`

One per question: the subject it tests. Field and course come from the subject; they are not stored.

| column | type | notes |
|---|---|---|
| `id` | bigint PK | |
| `question_id` | FK unique → `content_question` | CASCADE |
| `subject_id` | FK → `content_subject`, null | PROTECT; null when labeling failed |
| `confidence` | varchar | `high`, `medium`, `low` |
| `labeled_by` | varchar | `model:<openrouter id>`, `human`, `claude-code` |
| `source` | varchar | `ingest` (from files) or `app` (edited in the admin; never overwritten) |
| `prompt_version`, `taxonomy_version` | smallint, null | What the label was produced with |
| `note`, `rationale`, `gap` | text | Labeler output: notes, one-sentence reason, missing taxonomy topic |
| `content_hash` | varchar | Question hash when labeled (`label.is_stale` if it differs now) |
| `updated_at` | timestamp | |

### `content_label_secondary_subjects`

Many-to-many `Label.secondary_subjects`: up to two extra subjects the question also needs.

## Study (per user)

Every study table has a `user_id` foreign key to `accounts_user` (CASCADE: deleting a user deletes their
study data). They are written only by `study/services.py`, which keeps them consistent with each other; the one
exception, `reset_study_data`, erases one user's history (test accounts).

**Scheduling model: FSRS per subject or per flashcard**, decided by the exam's `item_type`, never by the user.
FSRS (Free Spaced Repetition Scheduler, library `fsrs`) works on `study_card` rows:

| | exam questions (`question`) | flashcards (`flashcard`) |
|---|---|---|
| a card schedules | the *subject*: answering any question of e.g. `mat.al.autovalores` reviews it | the flashcard itself |
| same item within 24 h | doesn't count, unless it's in the repeat queue | counts (FSRS handles same-day reviews) |
| when it comes back | a *different* question is preferred (never-seen, then the least recently seen outside a 2-day hold-back) | the same card, when due |
| learning steps | none | 1 min, 10 min; 10 min after a lapse (Anki's defaults) |
| Repeat (Again) | lapses the subject and queues the question | the card's own 10-minute step brings it back |

So for questions what's learned is the skill, not "question X is (a)"; for flashcards recall is the point. A
subject with both keeps them apart: its subject card moves only with question answers. FSRS runs without
fuzzing; review intervals follow the card's stability rounded to the minute (at least 10 minutes:
`study.models.Scheduler` lifts py-fsrs's whole-day minimum, which made every option read "1 day" after several
same-day reviews), and the intervals previewed on the rating buttons are the ones applied.

How one answer flows (`study.services`), the same whether browsing or in a study session:

1. `record_attempt` writes a `study_attempt` row, graded against `content_question.answer`, and updates the
   user's `study_questionrecord` for that question;
2. the attempt **counts for the schedule** (`counts_for_schedule`) when it's gradable and either it's a
   flashcard, or the question has a subject and the user didn't answer that same question in the previous
   24 h (re-answering a question whose answer you just saw isn't learning) unless it was in the user's repeat
   queue. Attempts that don't count are still stored and appear in statistics;
3. an answer that counts, right or wrong, waits for the user's rating (`rate_attempt`): **Repeat**
   (FSRS Again) / **Hard / Good / Easy**, offered with the next review each would give (`rating_options`).
   A wrong answer may be rated Good (misread, or easy once explained). Each review writes a
   `study_reviewlog` row. An answer that is never rated leaves the schedule alone.

An answer given without the connection reaches the server later, from the device's outbox (`record_once`), with
its rating: once per `client_id`, and recorded as of when it was given (up to 7 days back), so the 24 h rule and
the review use that time. An older answer arriving after a newer one leaves the question record's last result
alone, and its review is applied no earlier than the card's last review.

**Repeat queue** (questions only). The user can ask to see a specific question again soon: rating it Repeat (Again) sets
`study_questionrecord.repeat_requested_at`; a right answer clears it (rating it Repeat puts it back), and so do
Hard/Good/Easy (`set_repeat` toggles it directly, for answers that can't be rated). It is never set automatically (that
would train answer memorization).

**Explanations.** Each question has a default explanation (`content_question.explanation`) written by its
owner. A user may write their own (`study_questionrecord.explanation`), which only they see, in place of the
default; empty means "use the default", so only users who override pay for a row. Neither is part of the
question payload: the app loads them only when the user chooses to see them (`GET .../explanation`), before or
after answering.

A `study_questionrecord` row can exist for a question the user never answered (repeat queue, own
explanation): "seen" always means `times_seen > 0`, never "has a record".

**Study sessions** (`study_studysession`, mode `study`) serve items within the session's filters
(`next_in_session`), in this order:

1. flashcards in a learning step, once due (the steps are minutes apart);
2. questions in the repeat queue (after at least 3 other items);
3. due reviews, most overdue first: flashcards and questions of due subjects. While reviews remain, every 4th
   item is a new one (an item is new when it's the user's first answer to it), so new items don't starve;
4. never-seen items: flashcards in deck order, questions at random;
5. questions seen before, longest ago first (outside the 2-day hold-back when possible);
6. with nothing else left, flashcards in a learning step up to 20 minutes early (Anki's "learn ahead").

A question isn't served twice in a session (except from the repeat queue); a flashcard comes back whenever
it's due. `ahead_in_session` picks the next few items the same way, none twice, so the device can go on through
a dropped connection. There's no daily limit on new items. Skipped items are kept in the session's `settings` and not
served again in it.

### `study_fsrsprofile`

| column | type | notes |
|---|---|---|
| `id` | bigint PK | |
| `user_id` | FK unique → `accounts_user` | One per user, created on first use |
| `parameters` | json, null | The 21 FSRS weights; null = library defaults (flashcards: the same with w[3] = 3, so Easy on a new card means 3 days, as in Anki). Can be fitted to the user's `study_reviewlog` later |
| `desired_retention` | float | Target recall probability at review time (default 0.9) |
| `maximum_interval_days` | int | Longest interval between reviews (default 365) |
| `optimized_at` | timestamp, null | When `parameters` were last fitted |

### `study_studysession`

| column | type | notes |
|---|---|---|
| `id` | bigint PK | |
| `user_id` | FK → `accounts_user` | |
| `mode` | varchar | `study` (served questions), `review`, `mock_exam`; browsing has no session |
| `edition_id` | FK → `content_examedition`, null | The edition of a mock exam (SET NULL) |
| `started_at`, `ended_at` | timestamp | `ended_at` null while open |
| `settings` | json | `{"filters": {type, board, exam, edition, field, course, subject, status, q}, "skipped": [uid, ...], "brand": <id or null>}`: `brand` is the brand of the host the session started on, whose decks it keeps to |

Index: (`user`, `-started_at`).

### `study_attempt`

Append-only in the app (`reset_study_data` erases one user's): the source of truth for statistics and mastery.

| column | type | notes |
|---|---|---|
| `id` | bigint PK | |
| `user_id` | FK → `accounts_user` | |
| `question_id` | FK → `content_question` | PROTECT: a question with attempts can't be deleted |
| `session_id` | FK → `study_studysession`, null | SET NULL |
| `mode` | varchar | `practice` (browsing), `study`, `review`, `mock_exam` |
| `response` | json, null | The answer given; shape follows `question.kind` (`"B"`, `["A","C"]`, `42`) |
| `is_correct` | bool, null | Null when it can't be graded (annulled or open questions) |
| `time_spent_ms` | int, null | |
| `subject_id` | FK → `content_subject`, null | SET NULL; the question's subject at the time (labels may change later) |
| `counts_for_schedule` | bool | Gradable and either a flashcard, or has a subject and the same question wasn't answered in the previous 24 h (or it was in the repeat queue) |
| `created_at` | timestamp | When it was answered: for an answer sent late from the device's outbox, as of when it was given |
| `client_id` | uuid, null | The id the device gave the answer: sent again (a retry), it returns this attempt instead of a second one |

Indexes: (`user`, `question`), (`user`, `-created_at`), (`user`, `subject`). Unique (`user`, `client_id`) where
`client_id` is set (`attempt_once_per_client_id`).

### `study_questionrecord`

| column | type | notes |
|---|---|---|
| `id` | bigint PK | |
| `user_id`, `question_id` | FK | `question_id` CASCADE; unique together (`unique_user_question_record`) |
| `times_seen`, `times_correct` | int | Counters kept in step with `study_attempt` |
| `first_seen_at`, `last_seen_at` | timestamp, null | `last_seen_at` drives the 2-day hold-back |
| `last_correct` | bool, null | |
| `flagged` | bool | The user marked it (doubt, error, revisit) |
| `explanation` | text | The user's own explanation, shown to them instead of the default; empty = none |
| `explanation_updated_at` | timestamp, null | Set while there is one |
| `repeat_requested_at` | timestamp, null | In the user's repeat queue since then; set by the user (rating Repeat, or the toggle), cleared by Hard/Good/Easy or a right answer |

Index: (`user`, `last_seen_at`), for the 2-day hold-back.

### `study_card`

| column | type | notes |
|---|---|---|
| `id` | bigint PK | |
| `user_id` | FK | |
| `subject_id` | FK, null | The subject (exam questions); PROTECT. Unique with `user` when set |
| `question_id` | FK, null | The flashcard; PROTECT. Unique with `user` when set. Exactly one of `subject` / `question` is set |
| `state` | smallint | FSRS state: 1 learning, 2 review, 3 relearning |
| `step` | smallint, null | FSRS learning step (flashcards only: subjects have no steps) |
| `stability` | float, null | Days until recall probability drops to 90% |
| `difficulty` | float, null | 1 (easy) to 10 (hard) |
| `due` | timestamp | Next review; index (`user`, `due`) serves "what's due" |
| `last_review` | timestamp, null | |
| `reps`, `lapses` | int | Reviews, and times forgotten after being learned |
| `suspended` | bool | Excluded from review sessions |
| `created_at` | timestamp | |

### `study_reviewlog`

Append-only in the app (`reset_study_data` erases one user's): the history FSRS needs to fit a user's parameters.

| column | type | notes |
|---|---|---|
| `id` | bigint PK | |
| `user_id` | FK → `accounts_user` | |
| `card_id` | FK → `study_card` | CASCADE |
| `attempt_id` | FK unique → `study_attempt`, null | SET NULL; the answer that caused the review (one review per answer) |
| `rating` | smallint | 1 Again ("Repeat"), 2 Hard, 3 Good, 4 Easy: chosen by the user, for right or wrong answers |
| `reviewed_at` | timestamp | |
| `review_duration_ms` | int, null | |
| `state_before` | smallint | Card state before the review |
| `stability_after`, `difficulty_after`, `due_after` | | Card state after the review |

Indexes: (`user`, `reviewed_at`), (`card`, `reviewed_at`).

## Licensing and visibility

Every edition has a `license`; a question can override it (`question.license`). The effective license is
`question.license` if set, else `edition.license`.

| license | meaning | other users see it | allowed in paid decks |
|---|---|---|---|
| `private` | copyrighted or rights unknown; owner only | no | no |
| `public_domain` | public domain or openly licensed | yes | yes |
| `owned` | written by us | yes | no |
| `sellable` | written by us and cleared for sale | yes | yes |

- On first import, `rights.status` sets the edition license: `redistributable` → `public_domain`, anything
  else (`restricted`, `unknown`, missing) → `private`. Later imports keep whatever license the edition has.
- An uploaded Anki deck is created `sellable`: the uploader declares they hold the rights.
- Today every imported exam edition is `private` (POSCOMP: rights `unknown`; GRE: `restricted`).
- Code must go through the queryset methods, never filter on `license` by hand (they annotate the
  effective license as `resolved_license`):
  - `Question.objects.shareable()`: what users other than the owner may see;
  - `Question.objects.for_paid_decks()`: the only source for anything sold;
  - `Question.objects.visible_to(user)`: who sees what (below and in [security.md](security.md)).

## Brands

### `brands_brand`

| column | type | notes |
|---|---|---|
| `id` | bigint PK | |
| `host` | varchar, unique | The host name students open, lower case, without port (`amandapalacio.com.br`; `amanda.localhost` in development); must also be in `DJANGO_ALLOWED_HOSTS`. Set by admins only; the brand's teachers edit the name, logos, icon and colors in the teacher's area |
| `name` | varchar | Shown in the top bar, the tab title and the login page |
| `logo` | file, empty allowed | `brands/<file>` under `MEDIA_ROOT`: PNG, JPEG or WebP up to 1 MB, served by `GET /api/brand/logo` |
| `logo_dark` | file, empty allowed | The logo in light colors, for the top bar (always dark) and the dark theme's login page; the same rules, served by `GET /api/brand/logo-dark`; only with `logo`. Without it the frontend draws the logo as a light silhouette |
| `icon` | file, empty allowed | Square, at least 192 px; the same formats and size; the browser tab, the home screen and the manifest (`GET /api/brand/icon`). Without it, the brand's initial drawn on its top bar's color (`brands/icons.py`) |
| `accent`, `accent_dark`, `topbar` | `#rrggbb` | Links and buttons in the light theme; the same in the dark theme; the top bar. Refused when text on them would be hard to read (`brands/colors.py`); the rest of the palette is derived |
| `created_at`, `updated_at` | timestamp | `updated_at` versions the URLs of both logos and the icon (`?v=`) |

`brands_brand_owners` links a brand to its teachers (`accounts_user`).

## Security events

### `audit_event`

What happened, who and from where (security #10, `audit/`). The app's database user can only add and read rows
(`deploy/db/app-role.sql`); `prune_events` deletes those older than six months as the database owner. Read-only in the
admin, for admins only.

| column | type | notes |
|---|---|---|
| `id` | bigint PK | |
| `at` | timestamp, indexed | |
| `kind` | varchar | `login`, `login_failed`, `logout`, `throttled`, `password_check_failed`, `password_changed`, `password_link_sent`, `email_changed`, `role_changed`, `grant_given`, `grant_revoked`, `deck_uploaded`, `version_uploaded`, `version_applied`, `version_cancelled`, `upload_rejected`, `brand_changed`, `alert` |
| `user_id` | integer, null | Who did it, when logged in. Not a foreign key: deleting an account would have to update its events, which the app's user can't |
| `username` | varchar | Their username then; for a failed login, the one that was tried |
| `ip` | inet, null | The client's address, read like the login throttle reads it (two proxies in `deploy/`) |
| `detail` | jsonb | Ids, names and counts the event needs (deck, grant, student, file name and size, reason); never passwords, file contents or e-mail addresses |

Indexes on (`kind`, `at`), (`ip`, `at`), (`username`, `at`): the alerts count recent failures by address and username.

## Roles and access

The role (`accounts_user.role`) is the only thing to set on a user; `is_staff` / `is_superuser` follow from it.

| role | can do |
|---|---|
| anonymous | `GET /api/health`, `GET /api/brand` (+ its logos, icon and manifest), `GET /api/auth/csrf`, `POST /api/auth/login`, the set-password link (`/api/auth/password-link`, `/api/auth/set-password`), and the admin's login page; nothing else |
| `student` (default) | Studies the decks an active access grant opens (a teacher's catalog, or one deck), and reads the teacher's materials from level 2 (below it, their titles, locked); owns their study data and reading positions |
| `owner` (content owner) | Their own decks and materials (in the app only): upload, rename, publish/archive, view and edit cards, edit default explanations, give students their catalog at a level (teacher's area or admin) or one of their decks that isn't archived (admin), never revoke it, see aggregate statistics (from `TEACHING_MIN_STUDENTS` students who studied the deck: 5 in production, 1 elsewhere), edit their brand's name, logos, icon and colors (not its host or teachers); in the app's teacher area ("Professor(a)") or the admin, limited to their rows |
| `admin` | Everything (superuser), including users, revoking access, and all content (also editing any question in the app) |

Who sees which question (`Question.objects.visible_to`, the single gate for the API, media files and study
sessions; fails closed):

- logged out or deactivated: nothing;
- admins: everything;
- a deck's owner: their whole deck, whatever its license or status;
- anyone else: decks an active `content_accessgrant` (not revoked, not expired) opens, to the deck itself or to
  its owner's catalog (every deck the teacher owns, decks published later included, at any level), unless the deck
  is a draft that was never published (`open_to_students`), and only questions whose license is shareable: a grant never unlocks `private` content, except
  a `testing` grant (admins only, for test accounts; outside production only, `settings.TESTING_GRANTS`), which
  shows the whole deck whatever its license (a draft never published stays hidden). Through a catalog, an archived deck stays only for those who answered one of its cards
  (`study_attempt`): nobody who studied it loses it, and new subscribers don't get a retired deck.

Cards a new version removed (`removed`) are hidden from everyone, admins included.

**Students are never cut off.** Whatever happens to a deck once published (back to draft, archived, a new
version, its owner's role changed), a student with an active grant keeps it (an archived deck, through a catalog: once they've answered one of its cards); what they see may change, how
much they can reach may not. A deck with grants can't be deleted (`content_accessgrant.edition` is PROTECT) until an admin deletes them.

Students no longer see shareable content by default (e.g. POSCOMP): only what they've been given access to.

**Brands filter, they don't grant.** On a brand's host the lists (`/api/exams`, `/api/questions`, `/api/taxonomy`,
`/api/study/decks`, study sessions) keep to that brand's decks (`Question.objects.in_brand`, applied after
`visible_to`); a question of another brand the student may see still opens by its URL, and a brand never shows
a deck without a grant.

### `content_accessgrant`

| column | type | notes |
|---|---|---|
| `id` | bigint PK | |
| `user_id` | FK → `accounts_user` | CASCADE; the student |
| `edition_id` | FK → `content_examedition`, null | PROTECT; one deck, at level 1 (flashcards) only, or null for a catalog |
| `teacher_id` | FK → `accounts_user`, null | PROTECT; a subscription to this teacher's catalog (every deck they own), or null for one deck. Only content owners have a catalog (checked in the admin's form) |
| `level` | smallint | 1 flashcards, 2 adds materials, 3 adds study schedules (to come; today it opens what level 2 does). 1 for a deck's grant. An upgrade is a new grant at the higher level: the highest active one counts |
| `source` | varchar | `manual` (given by hand), `testing` (admins only, outside production: also shows private content, for test accounts); payments will add theirs |
| `granted_by_id` | FK → `accounts_user`, null | Who gave it |
| `created_at` | timestamp | |
| `expires_at` | timestamp, null | Null = doesn't expire (subscriptions will set it) |
| `revoked_at`, `revoked_by_id` | timestamp / FK, null | Set by an admin, with the "Revoke access" action or in the grant's edit form (clearing `revoked_at` there clears `revoked_by_id` too). Grants are revoked, not deleted, so the history stays; an admin can still delete one in the admin (a `grant_revoked` event with `deleted: true` remains), and deleting a user deletes theirs (CASCADE) |

Indexes (`user`, `edition`) and (`user`, `teacher`). Check constraints: exactly one of `edition` and `teacher`, with `level` 1 for a deck (`grant_deck_or_catalog`); a `testing` grant is to a deck (`testing_grant_per_deck`). Several grants may exist for one pair (history); one active grant is enough.

### `content_deckversion`

One upload of a flashcard deck's Anki package (`content/decks.py`). In the teacher's area a new version is
applied in one click, or checked first: a preview (`pending`) of what it would change, worked out on a copy, so
nothing changes until the owner applies it. Applying numbers it; cancelling deletes the row and its file. A new preview of a deck replaces an older one.

| column | type | notes |
|---|---|---|
| `id` | bigint PK | |
| `edition_id` | FK → `content_examedition` | CASCADE; the deck |
| `number` | smallint, null | 1, 2, …, given when applied; unique per deck. Null for a preview |
| `status` | varchar | `pending` (a preview) or `applied` |
| `uploaded_by_id` | FK → `accounts_user`, null | SET NULL |
| `uploaded_at`, `applied_at` | timestamp | |
| `based_on` | smallint, null | The deck's latest version when previewed: applying is refused if another one was applied since |
| `package` | varchar | The `.apkg`, relative to `INGEST_DATA_DIR` (`flashcards/anki_cards/packages/<random>.apkg`): kept, downloadable by the deck's owner. Empty for the version 1 recorded for decks uploaded before the history existed (migration 0010) |
| `changes` | json | `{"counts": {unchanged, updated, answer_changed, new, removed}, "overwritten_edits": n, "cards": {kind: [{number, uid, excerpt}]}, "warnings": [...]}`; cards are matched by uid (the number follows the Anki note). Updated: statement, explanation or figures changed, same answer; answer changed: the answer or annulment; new: also cards back after a version removed them. The card lists (at most 200 per kind) are kept only while it's a preview; warnings (at most 20) stay |

## Materials

Texts a teacher writes in Word (`materials/`), read in the app chapter by chapter. Who reads what
(`Material.objects.readable_by`, the single gate for the API and the pictures; fails closed):

- logged out or deactivated: nothing;
- admins: everything;
- the owner: their own, drafts and previews included;
- anyone else: a published material (`published_at` set: publishing can't be undone) whose license is shareable,
  of a teacher whose catalog they have through an active grant at level 2 or above. At level 1 the material is
  listed with a lock (`listed_to`), and reading it answers 403; a material that isn't listed answers 404. A deck's
  grant (one deck) opens no material, and neither does a `testing` grant.

A material's PDF (the one its teacher exported from the same document, when she uploaded it) is downloaded by the
same readers, with their full name (else what the app calls them) and e-mail at the foot of every page; each
download is a security event (`material_downloaded`). A preview (`?version=`) is for the owner and admins only. On a brand's host the list keeps to that brand's
teachers' materials (`in_brand`). A new version reaches students only once applied: they keep reading the current
one until then, and their place follows the chapters by key (a chapter that's gone counts as the first).

### `materials_material`

| column | type | notes |
|---|---|---|
| `id` | bigint PK | |
| `owner_id` | FK → `accounts_user` | PROTECT; the teacher |
| `title` | varchar | From the upload (the file's name when none is given); renamed in the teacher's area |
| `status` | varchar | `draft` (only its owner sees it) or `published` |
| `license` | varchar | As a deck's (above); an upload is created `sellable` (the uploader declares they hold the rights). Admins change it in the admin |
| `current_id` | FK → `materials_materialversion`, null | SET NULL; the version students read |
| `created_at`, `published_at` | timestamp | `published_at`: set when first published |

### `materials_materialversion`

One upload of a material's `.docx` (`materials/services.py`), with the PDF exported from it (uploaded with it or
added later; replacing it deletes the old file). The first is applied at once; later ones are a preview (`pending`)
until the owner applies them. Cancelling deletes the row, its pictures and its files; a new preview replaces an
older one.

| column | type | notes |
|---|---|---|
| `id` | bigint PK | |
| `material_id` | FK → `materials_material` | CASCADE |
| `number` | smallint, null | 1, 2, …, given when applied; unique per material. Null for a preview |
| `status` | varchar | `pending` or `applied` |
| `uploaded_by_id` | FK → `accounts_user`, null | SET NULL |
| `uploaded_at`, `applied_at` | timestamp | |
| `based_on` | smallint, null | The current version's number when previewed: applying is refused if another one was applied since |
| `document` | varchar | The `.docx`, relative to `INGEST_DATA_DIR` (`materials/uploads/<random>.docx`): kept, downloadable by the owner |
| `pdf` | varchar | The PDF, relative to `INGEST_DATA_DIR` (`materials/uploads/<random>.pdf`); empty: none, students can't download this version. Readers get a copy with their name on it; the owner, the file as uploaded |
| `pdf_pages` | integer | Its pages (0 without one) |
| `words` | integer | |
| `changes` | json | `{"counts": {unchanged, changed, new, removed}, "chapters": {changed, new, removed: [titles]}}`, chapters matched by key |
| `warnings` | json | What the conversion left out (the cover, pictures in formats browsers don't show) |

### `materials_chapter`

| column | type | notes |
|---|---|---|
| `id` | bigint PK | |
| `version_id` | FK → `materials_materialversion` | CASCADE |
| `position` | smallint | Order in the version |
| `key` | varchar | From the title, unique in the version: reading positions follow it across versions |
| `title`, `body` | varchar / text | `body`: Markdown; pictures as `img/<name>`, turned into URLs when served |
| `words` | integer | Letters-only words, for the reading time |
| `headings` | json | Its Heading 2 titles |

### `materials_materialimage`

| column | type | notes |
|---|---|---|
| `id` | bigint PK | |
| `version_id` | FK → `materials_materialversion` | CASCADE |
| `name` | varchar | As linked in the chapters; unique in the version |
| `file` | varchar | Under `MEDIA_ROOT` (`materials/<material>/<version>/<name>`); served by `content/views.py` to those who may read the material |
| `digest` | varchar | Part of its hash, added to its URL so a changed picture isn't cached |

### `materials_readingposition`

| column | type | notes |
|---|---|---|
| `id` | bigint PK | |
| `user_id` | FK → `accounts_user` | CASCADE |
| `material_id` | FK → `materials_material` | CASCADE; unique with the user |
| `chapter` | varchar | The chapter's key |
| `fraction` | float | How far into the chapter, 0 to 1 |
| `updated_at` | timestamp | The list puts the material read last first |

## Users and personal data

Personal data is kept out of `accounts_user` (the login table) and is reached only through `/api/me` (the
logged-in user's own rows, no ids in URLs) and the admin's user screen (admins only); see
[security.md](security.md#personal-data-low). Everything is optional: collect only what is used (LGPD). The CPF and a
required address will come with payments (at checkout), not before.

`accounts_user.email` is unique ignoring case (constraint `unique_email`, on `Lower(email)` where not empty);
changing it through the app needs the password. It will be required at sign-up.

### `accounts_profile`

One per user (`user_id` is the primary key; CASCADE), created the first time it's read or saved.

| column | type | notes |
|---|---|---|
| `full_name` | varchar(150) | One field: Brazilian names don't split into first/last cleanly |
| `preferred_name` | varchar(60) | What the app calls the user (top bar, home page); else the full name's first word, else the username (`User.display_name`) |
| `birth_date` | date, null | 1900 to today |
| `phone` | varchar(20) | Digits only (DDD + number, 10–13 digits) |
| `postal_code` | varchar(8) | CEP, 8 digits. The app fills the rest from ViaCEP (in the browser) |
| `street`, `number`, `complement`, `district`, `city` | varchar | Address; `district` = bairro |
| `state` | varchar(2) | UF (`BR_STATES`) |
| `goals` | text | What the user is studying for, in their words (≤ 2000 characters) |
| `daily_goal` | smallint, null | Answers per day, 1–1000: the progress bar on the home page |
| `time_zone` | varchar(64) | IANA name, saved automatically from the browser (not shown as a setting); "today", streaks and the activity calendar use it. Empty = the server's (UTC) |
| `updated_at` | timestamp | |

### `accounts_education`

| column | type | notes |
|---|---|---|
| `user_id` | FK → `accounts_user` | CASCADE |
| `level` | varchar | `high_school`, `technical`, `bachelor` (graduação), `specialization` (incl. MBA), `master`, `doctorate`, `other` |
| `course`, `institution` | varchar(150) | |
| `start_year`, `end_year` | smallint, null | 1940–2100; the end can't come before the start; for one in progress, the expected end |
| `status` | varchar | `in_progress`, `completed`, `incomplete` |
| `position` | smallint | Order shown; the API replaces the whole list (max 20) |

### `accounts_targetexam`

| column | type | notes |
|---|---|---|
| `user_id` | FK → `accounts_user` | CASCADE |
| `name` | varchar(150) | As the user wrote it: an exam of the app or any other (a public-service exam, ...) |
| `exam_id` | FK → `content_exam`, null | SET_NULL. Set automatically when the name is the title or slug of an exam the user can see; never one they can't (no existence leak) |
| `date` | date, null | The exam's date: the nearest future one is the home page's countdown |
| `position` | smallint | Order shown; the API replaces the whole list (max 20) |

## Home page numbers

No tables: `study/stats.py` computes them from the study tables on each request (`GET /api/study/home`,
`GET /api/study/progress`), limited to content the user can still see, except their activity history.

- **today**: due subjects and flashcards, the repeat queue, new questions/flashcards, answers today vs. `daily_goal`;
- **activity**: answers per day for 26 weeks, current and longest streak (a streak survives until the end of the
  day after the last answer), the last 7 days vs. the 7 before (answers, % right, time: `time_spent_ms`, each
  answer counting at most 5 minutes);
- **forecast**: reviews due per day for 7 days (overdue ones count today): subject cards and flashcard cards;
- **decks**: each flashcard deck's cards, new, due, in learning, learned and next review;
- **flagged**: how many questions the user flagged;
- **weak spots**: subjects (questions and flashcards apart) with the lowest share of right answers in the last 90 days
  (at least 5 answers, at least one wrong), top 5;
- **progress** (per subject with exam questions, optionally one exam): questions, seen, answers, right, FSRS
  retrievability of the subject's card and its next review;
- **next exam**: the nearest `accounts_targetexam` with a date from today on.

All days are the user's days (`accounts_profile.time_zone`).

## How the data gets there

`python manage.py import_ingest` (see [code-map.md](code-map.md)) reads:

| file | becomes |
|---|---|
| `data/taxonomy.yaml` | `content_field`, `content_course`, `content_subject`, `content_subject_requires` |
| `data/<kind>/<exam>/exams/<edition>.json` | `content_exam`, `content_examedition`, `content_question` |
| `data/<kind>/<exam>/media/<edition>/*.png` | `content_figure` + files in `MEDIA_ROOT` |
| `data/<kind>/<exam>/labels/<edition>.json` | `content_label`, `content_label_secondary_subjects` |

Re-running it is safe: rows are upserted by their stable ids (subject id, exam slug, edition, question
`uid`) and no subject, edition, question or label is deleted (a question's figures and the prerequisite and
secondary-subject links follow the files). Edits made in the app win (unless the deck's owner uploads a new version, below): a `locked` question keeps its content, a label
with `source = app` is kept, an explanation saved in the app is kept (the importer fills `explanation` only
from a question's optional `explanation` key, Anki decks so far), and an edition's license is only set when
the edition is created.

**A new version of a deck** (its owner uploads an `.apkg` for an existing deck, `content/decks.py`) imports with
`replace`: like a streaming catalog, the new version replaces everything. Cards keep their numbers (matched by
their Anki note), so students keep their progress; edits made in the app and app-edited explanations are
overwritten; cards missing from the new version get `removed` (hidden, history kept); a card whose answer (or
annulment) changed starts over for every student (`restart_cards`: back to its first learning step, due now;
answers and review logs kept), since what they learned no longer holds. In the teacher's area it's
applied in one click or previewed first; each version is kept ([`content_deckversion`](#content_deckversion)).

Owners and boards set in the admin are never overwritten:

- **owner** (set only when the edition is created): `--owner <username>`, else the owner of the exam's other editions if they all have the same one
  (exam questions only; flashcard decks are never given a guessed owner). A brand-new exam has no editions
  to inherit from, so its first import needs `--owner`, or its editions have no owner and only admins see
  them;
- **board** (filled only when empty): the exam gets the source's `board`; an edition gets its own only when
  `board_for(edition)` differs from it (POSCOMP: Fundatec from 2016).
