/**
 * The teacher's area ("Professor(a)"), for deck owners (admins see every deck): `/teaching` lists their decks and
 * uploads new ones; `/teaching/:deckId` renames, publishes or archives a deck, uploads a new version, gives
 * students access and shows the deck's statistics. Statistics are aggregate only and appear once the deck has
 * enough students (the server decides: teaching/stats.py). Cards are browsed and edited in the Flashcards
 * section, where the owner gets "Edit card".
 */
import { useState, type FormEvent } from "react";
import { Link, useParams } from "react-router";
import type { Schemas } from "../api/client";
import {
  useAddStudent,
  useDeckStats,
  useDeckStudents,
  useTeachingDecks,
  useUpdateDeck,
  useUploadDeck,
} from "../api/hooks";
import { useLocale, useName, useNumberFormat, useT } from "../lib/lang";
import { shortDate } from "../lib/stats";
import { Markdown } from "../components/Markdown";
import { Section, Tile } from "./HomePage";

type Deck = Schemas["TeachingDeckOut"];

const browseUrl = (d: Deck) => `/flashcards?exam=${d.exam}&edition=${encodeURIComponent(d.edition)}`;

export function TeachingPage() {
  const decks = useTeachingDecks();
  const t = useT();
  const m = t.teaching;
  return (
    <div className="home teaching">
      <div>
        <h1>{m.title}</h1>
        <p className="muted">{m.intro}</p>
      </div>
      {decks.isPending && <p className="muted">{t.common.loading}</p>}
      {decks.isError && <p className="error">{decks.error.message}</p>}
      {decks.data && (
        <>
          {decks.data.length === 0 && (
            <div className="card empty">
              <p>{m.none}</p>
            </div>
          )}
          <ul className="deck-list">
            {decks.data.map((d) => (
              <li key={d.id} className="card deck">
                <h2>{d.title}</h2>
                <p className="deck-counts">
                  <span
                    className={`tag status-${d.status}`}
                    title={d.in_revision ? m.revisionHint : m.statusHints[d.status]}
                  >
                    {d.in_revision ? m.inRevision : (m.statuses[d.status] ?? d.status)}
                  </span>{" "}
                  <span className="muted">{m.counts(d.cards, d.students)}</span>
                </p>
                {d.owner && decks.data.some((x) => x.owner !== d.owner) && <p className="muted">{m.owner(d.owner)}</p>}
                {!d.students_can_see && <p className="warn-note">{m.hidden}</p>}
                <div className="actions">
                  <Link className="button primary" to={`/teaching/${d.id}`}>
                    {m.manage}
                  </Link>
                  <Link className="button" to={browseUrl(d)}>
                    {m.browse}
                  </Link>
                </div>
              </li>
            ))}
          </ul>
          <Section title={m.uploadNew}>
            <p className="muted">{m.uploadHint}</p>
            <UploadForm />
          </Section>
        </>
      )}
    </div>
  );
}

/** A new deck (no `deck`) or a new version of `deck`. */
function UploadForm({ deck }: { deck?: Deck }) {
  const upload = useUploadDeck(deck?.id);
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [rights, setRights] = useState(false);
  const [formKey, setFormKey] = useState(0); // a fresh file input after each upload
  const t = useT();
  const m = t.teaching;

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    upload.mutate(
      { file, title: title.trim() || undefined, rights },
      { onSuccess: () => (setFile(null), setTitle(""), setRights(false), setFormKey((k) => k + 1)) },
    );
  }

  const result = upload.data;
  return (
    <form className="teaching-form" onSubmit={submit} key={formKey}>
      <label className="field">
        <span>{m.file}</span>
        <input type="file" accept=".apkg" required onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      </label>
      {!deck && (
        <label className="field">
          <span>{m.deckTitle}</span>
          <input type="text" value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
        </label>
      )}
      <label className="editor-check">
        <input type="checkbox" checked={rights} onChange={(e) => setRights(e.target.checked)} required />
        {m.rights}
      </label>
      <div>
        <button className="primary" type="submit" disabled={!file || !rights || upload.isPending}>
          {upload.isPending ? m.uploading : m.upload}
        </button>
      </div>
      {upload.isError && <p className="error">{upload.error.message}</p>}
      {result && !upload.isPending && (
        <div className="upload-result" role="status">
          <p>
            {result.created ? m.created(result.cards) : m.updated(result.cards)}{" "}
            {result.created && <Link to={`/teaching/${result.deck.id}`}>{m.manage} ›</Link>}
          </p>
          {result.warnings.length > 0 && (
            <details>
              <summary>{m.warnings}</summary>
              <ul>
                {result.warnings.map((w) => (
                  <li key={w}>{w}</li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}
    </form>
  );
}

// --- one deck --------------------------------------------------------------------------------------------
export function TeachingDeckPage() {
  const { deckId = "" } = useParams();
  const decks = useTeachingDecks();
  const t = useT();
  if (decks.isPending) return <p className="muted">{t.common.loading}</p>;
  if (decks.isError) return <p className="error">{decks.error.message}</p>;
  const deck = decks.data.find((d) => d.id === Number(deckId));
  if (!deck) return <p className="error">{t.decks.notFound}</p>;
  return <DeckView deck={deck} />;
}

function DeckView({ deck }: { deck: Deck }) {
  const t = useT();
  const m = t.teaching;
  return (
    <div className="home teaching">
      <nav>
        <Link className="button" to="/teaching">
          {m.myDecks}
        </Link>
      </nav>
      <h1>{deck.title}</h1>
      <DeckSettings key={deck.id} deck={deck} />
      <Students deck={deck} />
      <Stats deck={deck} />
    </div>
  );
}

function DeckSettings({ deck }: { deck: Deck }) {
  const update = useUpdateDeck(deck.id);
  const [title, setTitle] = useState(deck.title);
  const t = useT();
  const m = t.teaching;
  return (
    <Section title={m.deck}>
      {!deck.students_can_see && <p className="warn-note">{m.hidden}</p>}
      <form
        className="teaching-form row"
        onSubmit={(e) => (e.preventDefault(), title.trim() && update.mutate({ title: title.trim() }))}
      >
        <label className="field grow">
          <span>{m.name}</span>
          <input type="text" value={title} maxLength={200} required onChange={(e) => setTitle(e.target.value)} />
        </label>
        <button type="submit" disabled={update.isPending || !title.trim() || title.trim() === deck.title}>
          {t.common.save}
        </button>
      </form>
      <fieldset className="status-choice" disabled={update.isPending}>
        <legend>{m.status}</legend>
        {(["draft", "published", "archived"] as const).map((s) => (
          <label key={s}>
            <input
              type="radio"
              name="status"
              checked={deck.status === s}
              onChange={() => update.mutate({ status: s })}
            />
            <span>
              <strong>{m.statuses[s]}</strong>{" "}
              <span className="muted">
                · {s === "draft" && (deck.in_revision || deck.status !== "draft") ? m.revisionHint : m.statusHints[s]}
              </span>
            </span>
          </label>
        ))}
      </fieldset>
      {update.isError && <p className="error">{update.error.message}</p>}
      <h3>{m.cards}</h3>
      <p className="muted">
        {m.counts(deck.cards, deck.students)}. {m.cardsHint}
      </p>
      <Link className="button" to={browseUrl(deck)}>
        {m.browse}
      </Link>
      <h3>{m.uploadVersion}</h3>
      <p className="muted">{m.versionHint}</p>
      <UploadForm deck={deck} />
    </Section>
  );
}

function Students({ deck }: { deck: Deck }) {
  const students = useDeckStudents(deck.id);
  const add = useAddStudent(deck.id);
  const [who, setWho] = useState("");
  const [until, setUntil] = useState("");
  const t = useT();
  const m = t.teaching;
  const locale = useLocale();
  const date = (iso: string) => new Date(iso).toLocaleDateString(locale);
  const archived = deck.status === "archived";

  function submit(e: FormEvent) {
    e.preventDefault();
    add.mutate({ student: who.trim(), expires_at: until || null }, { onSuccess: () => (setWho(""), setUntil("")) });
  }

  return (
    <Section title={m.students(students.data?.length ?? deck.students)}>
      {!archived && (
        <form className="teaching-form row" onSubmit={submit}>
          <label className="field grow">
            <span>{m.student}</span>
            <input type="text" value={who} required maxLength={254} onChange={(e) => setWho(e.target.value)} />
          </label>
          <label className="field">
            <span>{m.until}</span>
            <input type="date" value={until} onChange={(e) => setUntil(e.target.value)} />
          </label>
          <button className="primary" type="submit" disabled={!who.trim() || add.isPending}>
            {m.give}
          </button>
        </form>
      )}
      {add.isError && <p className="error">{add.error.message}</p>}
      {add.data && !add.isPending && <p role="status">{m.given(add.data.name)}</p>}
      {students.isPending && <p className="muted">{t.common.loading}</p>}
      {students.data?.length === 0 && <p className="muted">{m.noStudents}</p>}
      {!!students.data?.length && (
        <div className="table-scroll">
          <table className="summary-table">
            <thead>
              <tr>
                <th>{m.studentColumn}</th>
                <th>{m.since}</th>
                <th>{m.untilShort}</th>
              </tr>
            </thead>
            <tbody>
              {students.data.map((s) => (
                <tr key={s.username}>
                  <td>
                    {s.name} <span className="muted">@{s.username}</span>
                    {s.testing && (
                      <>
                        {" "}
                        <span className="tag secondary">{m.testing}</span>
                      </>
                    )}
                  </td>
                  <td>{date(s.since)}</td>
                  <td>{s.expires_at ? date(s.expires_at) : m.forever}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="muted">{m.revokeNote}</p>
    </Section>
  );
}

function Stats({ deck }: { deck: Deck }) {
  const stats = useDeckStats(deck.id);
  const t = useT();
  const m = t.teaching;
  const nf = useNumberFormat();
  const name = useName();
  const [hovered, setHovered] = useState<number | null>(null);
  const locale = useLocale();
  if (stats.isPending)
    return (
      <Section title={m.stats}>
        <p className="muted">{t.common.loading}</p>
      </Section>
    );
  if (stats.isError)
    return (
      <Section title={m.stats}>
        <p className="error">{stats.error.message}</p>
      </Section>
    );
  const s = stats.data;
  if (!s.available)
    return (
      <Section title={m.stats}>
        <p className="muted">{m.statsLocked(s.min_students, s.students)}</p>
      </Section>
    );

  const percent = (rate: number | null) => (rate === null ? "–" : `${Math.round(rate * 100)}%`);
  const max = Math.max(1, ...s.per_day.map((d) => d.answers));
  const day = (iso: string, options?: Intl.DateTimeFormatOptions) => shortDate(iso, options, locale);
  const describe = (i: number) =>
    m.dayAnswers(day(s.per_day[i].day, { weekday: "short", day: "numeric", month: "short" }), s.per_day[i].answers);
  return (
    <Section title={m.stats}>
      <p className="muted">{m.statsNote}</p>
      <div className="tiles">
        <Tile label={m.active7} value={nf.format(s.active_7d ?? 0)} note={m.ofStudents(s.students)} />
        <Tile label={m.active30} value={nf.format(s.active_30d ?? 0)} note={m.ofStudents(s.students)} />
        <Tile label={m.answers30} value={nf.format(s.answers_30d ?? 0)} />
        <Tile label={m.correct30} value={percent(s.correct_rate_30d)} />
      </div>

      <h3>{m.perDay}</h3>
      <p className="muted">{m.perDayHint}</p>
      {s.per_day.some((d) => d.answers > 0) ? (
        <>
          <div
            className="columns days-30"
            onMouseLeave={() => setHovered(null)}
            role="img"
            aria-label={s.per_day.map((_, i) => describe(i)).join("; ")}
          >
            {s.per_day.map((d, i) => (
              <div
                key={d.day}
                className={`column-slot${hovered === i ? " hover" : ""}`}
                onMouseEnter={() => setHovered(i)}
              >
                <div className="column" style={{ height: `${(d.answers / max) * 110}px` }}>
                  {d.answers > 0 && <div className="series-1" style={{ flexGrow: 1 }} />}
                </div>
                {(s.per_day.length - 1 - i) % 7 === 0 && <span className="column-label">{day(d.day)}</span>}
              </div>
            ))}
          </div>
          <p className="muted readout" aria-hidden>
            {hovered !== null ? describe(hovered) : m.pointAtDay}
          </p>
        </>
      ) : (
        <p className="muted">{m.noAnswers}</p>
      )}

      <h3>{m.hardest}</h3>
      <p className="muted">{m.hardestHint}</p>
      {s.hardest.length === 0 ? (
        <p className="muted">{m.noHardest}</p>
      ) : (
        <ol className="hardest">
          {s.hardest.map((h) => (
            <li key={h.uid}>
              <Link to={`/questions/${h.uid}`}>{t.list.cardNumber(h.number)}</Link>{" "}
              <span className="muted">{m.wrongRate(percent(h.wrong_rate), h.answers)}</span>
              <Markdown className="excerpt">{h.excerpt}</Markdown>
            </li>
          ))}
        </ol>
      )}

      {s.subjects.length > 0 && (
        <>
          <h3>{m.subjects}</h3>
          <div className="table-scroll">
            <table className="summary-table">
              <thead>
                <tr>
                  <th>{m.subject}</th>
                  <th>{m.answers}</th>
                  <th>{m.right}</th>
                </tr>
              </thead>
              <tbody>
                {s.subjects.map((x) => (
                  <tr key={x.id}>
                    <td>{name(x.names)}</td>
                    <td>{nf.format(x.answers)}</td>
                    <td>{percent(x.correct_rate)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </Section>
  );
}
