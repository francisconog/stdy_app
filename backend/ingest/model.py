"""The shared contract between exam sources and the generic stages: data/<kind>/<exam>/exams/<edition>.json.

{
  "exam": {
    "exam": "poscomp", "title": "POSCOMP", "edition": "2026", "year": 2026,
    "rights": {"status": "unknown", "holder": "...", "basis": "...", "notice": null, "url": "..."},
                                                     # see sources/base.py RIGHTS_STATUSES; the app must not
                                                     # republish anything that isn't "redistributable"
    "source": "raw/2026/caderno_2026.md",          # relative to data/<kind>/<exam>/
    "n_questions": 70, "n_alternatives": 4,
    "sections": {"1": [1, 20], ...},                 # exam section -> question number range
    "parser_version": 2, "warnings": [],
    "edition_title": "Criminologia"                  # optional: a deck's name, the edition's title in the app
  },
  "questions": [{
    "uid": "poscomp-2026-01",                        # globally unique: exam-edition-number
    "number": 1,
    "kind": "single_choice",                         # see KINDS
    "group": null,                                   # questions sharing a passage/context share a group id
    "exam_section": 1,
    "stem": "markdown, figures as ![caption](media/<edition>/file.png)",
    "alternatives": [{"letter": "A", "text": "..."}], # single_choice / multiple_select; [] otherwise
    "items": [],                                     # true_false_items: [{"label": "0", "text": "..."}]
    "figures": [{"path": "media/2026/x.png", "caption": "..."}],
    "answer": "D",                                   # see KINDS; null when annulled
    "annulled": false,
    "source_field": null,                            # area/field as printed in the answer key, if any
    "stats": {"p_correct": 84},                      # optional, from the answer key (GRE: % answering correctly)
    "explanation": "markdown",                       # optional, from the source (Anki: the card's justification);
                                                     # import_ingest uses it as the default explanation
    "content_hash": "sha256 of stem + alternatives", # keys the label cache
    "warnings": []
  }]
}
"""

# kind -> shape of `answer`
KINDS = {
    "single_choice": "one letter, e.g. 'D'",
    "multiple_select": "list of letters, e.g. ['A', 'C']",
    "true_false_items": "list of booleans, one per item (ANPEC 'V/F' questions)",
    "numeric": "number or string, e.g. 42 or '0.5' (ANPEC 0-99, GRE numeric entry)",
    "open": "null or a reference answer (ENADE discursive questions)",
}

QUESTION_KEYS = ["uid", "number", "kind", "group", "exam_section", "stem", "alternatives", "items", "figures",
                 "answer", "annulled", "source_field", "stats", "answers_by_key", "explanation", "content_hash",
                 "warnings"]


def question(**fields) -> dict:
    """Normalize a question dict: defaults for optional fields, keys in a stable order."""
    fields.setdefault("kind", "single_choice")
    fields.setdefault("group", None)
    fields.setdefault("items", [])
    if fields["kind"] not in KINDS:
        raise ValueError(f"unknown question kind {fields['kind']!r}; expected one of {list(KINDS)}")
    return {k: fields[k] for k in QUESTION_KEYS if k in fields}


def edition_year(edition: str) -> int | None:
    """Most editions start with a year ('2026', '2017-tipo1'); None for editions without one."""
    head = edition[:4]
    return int(head) if head.isdigit() else None
