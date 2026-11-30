/**
 * The Flashcards section: the decks the user can study, each with what's due and what's new (like Anki's deck
 * list); Study starts a session on one deck (or all of them), Browse lists a deck's cards. Exam questions live in
 * their own section (ExamsPage). The deck being browsed and its filters live in the URL; narrowing a deck (by
 * subject, status or search) also narrows what "Study" serves.
 */
import { useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import type { Schemas } from "../api/client";
import { useDecks, useOverview, useStartSession, useTaxonomy, type QuestionFilters } from "../api/hooks";
import { QuestionList } from "../components/QuestionList";
import { SubjectFilter } from "../components/SubjectFilter";
import { useT } from "../lib/lang";
import { useTimeFormat } from "../lib/time";

type Deck = Schemas["DeckOut"];
const LEARN_AHEAD_MS = 20 * 60_000; // a session serves cards in a learning step this early (study/services.py)

/** The deck has something a session would serve now. */
function studiable(d: Deck): boolean {
  const soon = d.next_due !== null && new Date(d.next_due).getTime() - Date.now() <= LEARN_AHEAD_MS;
  return d.due + d.new > 0 || soon;
}

export function FlashcardsPage() {
  const [params] = useSearchParams();
  const decks = useDecks();
  const exam = params.get("exam");
  const edition = params.get("edition");
  const deck = decks.data?.find((d) => d.exam === exam && d.edition === edition);
  const t = useT();

  if (decks.isPending) return <p className="muted">{t.common.loading}</p>;
  if (decks.isError) return <p className="error">{decks.error.message}</p>;
  if (exam && edition) {
    if (!deck) return <p className="error">{t.decks.notFound}</p>;
    return <DeckCards deck={deck} />;
  }
  return <DeckList decks={decks.data} />;
}

function useStudy() {
  const start = useStartSession();
  const navigate = useNavigate();
  return {
    start: (filters: QuestionFilters) => start.mutate(filters, { onSuccess: (s) => navigate(`/study/${s.id}`) }),
    pending: start.isPending,
    error: start.isError ? start.error.message : null,
  };
}

function DeckList({ decks }: { decks: Deck[] }) {
  const study = useStudy();
  const due = decks.reduce((n, d) => n + d.due, 0);
  const fresh = decks.reduce((n, d) => n + d.new, 0);
  const t = useT();
  const time = useTimeFormat();

  if (!decks.length)
    return (
      <div className="card empty">
        <p>{t.decks.none}</p>
      </div>
    );

  return (
    <div className="flashcards-page">
      <section className="card study-panel">
        <div>
          <p className="study-count">
            <strong>{due}</strong> {t.decks.cardsDue(due)}
          </p>
          <p className="muted">{t.decks.newAcross(fresh, decks.length)}</p>
          {study.error && <p className="error">{study.error}</p>}
        </div>
        {decks.length > 1 && (
          <div className="study-actions">
            <button
              className="primary"
              disabled={!decks.some(studiable) || study.pending}
              onClick={() => study.start({ type: "flashcard" })}
            >
              {t.decks.studyAll}
            </button>
          </div>
        )}
      </section>

      <ul className="deck-list">
        {decks.map((d) => (
          <li key={`${d.exam}/${d.edition}`} className="card deck">
            <h2>{d.title}</h2>
            {d.in_revision && <InRevision />}
            <p className="deck-counts">
              <span className={d.due ? "due" : "muted"}>{t.decks.due(d.due)}</span>
              {d.learning > 0 && <span className="muted">{t.decks.learning(d.learning)}</span>}
              <span className="muted"> · </span>
              <span className={d.new ? "new" : "muted"}>{t.decks.fresh(d.new)}</span>
              <span className="muted">{t.decks.cards(d.cards)}</span>
            </p>
            {!d.due && d.next_due && <p className="muted">{t.decks.nextReview(time.due(d.next_due))}</p>}
            <div className="actions">
              <button
                className="primary"
                disabled={!studiable(d) || study.pending}
                onClick={() => study.start({ type: "flashcard", exam: d.exam, edition: d.edition })}
              >
                {t.decks.study}
              </button>
              <Link className="button" to={`/flashcards?exam=${d.exam}&edition=${d.edition}`}>
                {t.decks.browse}
              </Link>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** What narrows a deck's cards (the deck itself is in the URL too). */
const DECK_FILTERS = ["field", "course", "subject", "status", "q"] as const;

function DeckCards({ deck }: { deck: Deck }) {
  const [params, setParams] = useSearchParams();
  const study = useStudy();
  const taxonomy = useTaxonomy("flashcard", { exam: deck.exam, edition: deck.edition });
  const page = Number(params.get("page") ?? 1);
  const filters: QuestionFilters = {
    ...Object.fromEntries(DECK_FILTERS.flatMap((k) => (params.get(k) ? [[k, params.get(k)!]] : []))),
    type: "flashcard",
    exam: deck.exam,
    edition: deck.edition,
  };
  const narrowed = DECK_FILTERS.some((k) => filters[k]);
  const overview = useOverview(filters, narrowed);
  const [search, setSearch] = useState(filters.q ?? "");
  const t = useT();

  /** Set one filter, clearing the ones that depend on it, and go back to page 1. */
  function set(key: (typeof DECK_FILTERS)[number], value: string) {
    const next = new URLSearchParams(params);
    const dependents: Record<string, string[]> = { field: ["course", "subject"], course: ["subject"] };
    for (const k of [key, ...(dependents[key] ?? []), "page"]) next.delete(k);
    if (value) next.set(key, value);
    setParams(next);
  }

  // narrowed by subject, status or search: the counts and the Study button are about the matching cards
  const counts = narrowed ? overview.data : undefined;
  const canStudy = narrowed ? !!counts && counts.due_flashcards + counts.new > 0 : studiable(deck);

  return (
    <div className="flashcards-page">
      <nav className="question-nav">
        <Link className="button" to="/flashcards">
          {t.decks.allDecks}
        </Link>
      </nav>
      <section className="card study-panel">
        <div>
          <h1 className="deck-title">{deck.title}</h1>
          {deck.in_revision && <InRevision />}
          <p className="muted">
            {!narrowed
              ? t.decks.deckCounts(deck.due, deck.new, deck.cards)
              : counts
                ? t.decks.matching(counts.due_flashcards, counts.new, counts.questions)
                : t.exams.counting}
          </p>
          {study.error && <p className="error">{study.error}</p>}
        </div>
        <div className="study-actions">
          <button className="primary" disabled={!canStudy || study.pending} onClick={() => study.start(filters)}>
            {narrowed ? t.decks.studyFiltered : t.decks.studyDeck}
          </button>
        </div>
      </section>
      <section className="filters card">
        <SubjectFilter
          taxonomy={taxonomy.data}
          field={filters.field}
          course={filters.course}
          subject={filters.subject}
          onChange={set}
        />
        <select value={filters.status ?? ""} onChange={(e) => set("status", e.target.value)} aria-label={t.account.status}>
          <option value="">{t.common.anyStatus}</option>
          {(["unseen", "seen", "wrong"] as const).map((k) => (
            <option key={k} value={k}>
              {t.common.status[k]}
            </option>
          ))}
        </select>
        <form
          className="search"
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            set("q", search.trim());
          }}
        >
          <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t.filters.searchCards} />
        </form>
      </section>
      <QuestionList
        filters={filters}
        page={page}
        listQuery={params.toString()}
        onPage={(p) => {
          const next = new URLSearchParams(params);
          next.set("page", String(p));
          setParams(next);
          window.scrollTo(0, 0);
        }}
        noun="card"
      />
    </div>
  );
}

/** Its teacher moved the deck back to draft to revise it: students keep it, and are told cards may change. */
function InRevision() {
  const t = useT().decks;
  return (
    <p>
      <span className="tag warn" title={t.inRevisionHint}>
        {t.inRevision}
      </span>
    </p>
  );
}
