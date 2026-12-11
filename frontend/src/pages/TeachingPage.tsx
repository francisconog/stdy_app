/**
 * The teacher's area ("Professor(a)"), for deck owners (admins see every deck): `/teaching` lists their decks and
 * uploads new ones; `/teaching/:deckId` renames, publishes or archives a deck, previews and applies a new
 * version (with the deck's history of versions) and shows the deck's statistics; `/teaching/students` gives
 * students the teacher's catalog (every deck she owns) at a level; `/teaching/brand` edits her brand
 * (TeachingBrandPage). Statistics are aggregate only and appear once
 * enough students have studied the deck (the server decides: teaching/stats.py). Cards are browsed and edited in
 * the Flashcards section, where the owner gets "Edit card".
 */
import { Fragment, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router";
import type { Schemas } from "../api/client";
import {
  useAddStudent,
  useApplyVersion,
  useCancelVersion,
  useDeckStats,
  useDeckVersions,
  useMe,
  useTeachingDecks,
  useTeachingStudents,
  useUpdateDeck,
  useUploadDeck,
  useUploadVersion,
  versionPackageUrl,
} from "../api/hooks";
import { useLocale, useName, useNumberFormat, useT } from "../lib/lang";
import { shortDate } from "../lib/stats";
import { Markdown } from "../components/Markdown";
import { Section, Tile } from "./HomePage";

type Deck = Schemas["TeachingDeckOut"];
type Version = Schemas["DeckVersionOut"];
type Level = Schemas["TeachingStudentIn"]["level"] & number;

const LEVELS = [1, 2, 3] as const;

const CHANGED = ["updated", "answer_changed", "new", "removed"] as const;
const KINDS = ["unchanged", ...CHANGED] as const;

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
        <div className="actions">
          <Link className="button" to="/teaching/students">
            {m.studentsLink}
          </Link>
          <Link className="button" to="/teaching/materials">
            {t.teachingMaterials.link}
          </Link>
          <Link className="button" to="/teaching/brand">
            {m.brandLink}
          </Link>
        </div>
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

/** The package and the rights declaration: a new deck's form and a new version's. */
function PackageFields(props: { onFile: (f: File | null) => void; rights: boolean; onRights: (r: boolean) => void }) {
  const m = useT().teaching;
  return (
    <>
      <label className="field">
        <span>{m.file}</span>
        <input type="file" accept=".apkg" required onChange={(e) => props.onFile(e.target.files?.[0] ?? null)} />
      </label>
      <label className="editor-check">
        <input type="checkbox" checked={props.rights} onChange={(e) => props.onRights(e.target.checked)} required />
        {m.rights}
      </label>
    </>
  );
}

/** A new deck, created as a draft. */
function UploadForm() {
  const upload = useUploadDeck();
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
        <span>{m.deckTitle}</span>
        <input type="text" value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
      </label>
      <PackageFields onFile={setFile} rights={rights} onRights={setRights} />
      <div>
        <button className="primary" type="submit" disabled={!file || !rights || upload.isPending}>
          {upload.isPending ? m.uploading : m.upload}
        </button>
      </div>
      {upload.isError && <p className="error">{upload.error.message}</p>}
      {result && !upload.isPending && (
        <div className="upload-result" role="status">
          <p>
            {m.created(result.cards)} <Link to={`/teaching/${result.deck.id}`}>{m.manage} ›</Link>
          </p>
          <Warnings warnings={result.warnings} />
        </div>
      )}
    </form>
  );
}

function Warnings({ warnings }: { warnings: string[] }) {
  const m = useT().teaching;
  if (warnings.length === 0) return null;
  return (
    <details>
      <summary>{m.warnings}</summary>
      <ul>
        {warnings.map((w) => (
          <li key={w}>{w}</li>
        ))}
      </ul>
    </details>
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
      <Versions deck={deck} />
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
    </Section>
  );
}

// --- versions ----------------------------------------------------------------------------------------------
/** "Updated: 1", "New: 2": the kinds of change a version has (without "unchanged" in the history), each kept on
 * one line. */
function useChangeText() {
  const m = useT().teaching;
  const nf = useNumberFormat();
  return (counts: Version["counts"], withUnchanged: boolean) => {
    const kinds = KINDS.filter((k) => (counts[k] ?? 0) > 0 && (withUnchanged || k !== "unchanged"));
    return kinds.map((k, i) => (
      <Fragment key={k}>
        <span className="change">
          {m.changes[k]}: {nf.format(counts[k] ?? 0)}
        </span>
        {i < kinds.length - 1 && " · "}
      </Fragment>
    ));
  };
}

/** A new version: applied in one click, or checked first (what it changes, card by card) and then applied or
 * cancelled; below, the deck's history, each version's .apkg downloadable. */
function Versions({ deck }: { deck: Deck }) {
  const versions = useDeckVersions(deck.id);
  const apply = useApplyVersion(deck.id);
  const [done, setDone] = useState<Version | null>(null); // the version just applied
  const t = useT();
  const m = t.teaching;
  const locale = useLocale();
  const changeText = useChangeText();
  const when = (iso: string) => new Date(iso).toLocaleString(locale, { dateStyle: "short", timeStyle: "short" });
  const pending = versions.data?.find((v) => v.status === "pending");
  const applied = versions.data?.filter((v) => v.status === "applied") ?? [];

  return (
    <Section title={m.versions}>
      <h3>{m.uploadVersion}</h3>
      <p className="muted">{m.versionHint}</p>
      {pending ? (
        <Preview deck={deck} version={pending} apply={apply} onApplied={setDone} />
      ) : (
        <VersionForm deck={deck} onApplied={setDone} />
      )}
      {done && !pending && (
        <div className="upload-result" role="status">
          <p>
            {m.appliedVersion(done.number ?? 0)} {changeText(done.counts, false)}
          </p>
          <Warnings warnings={done.warnings} />
        </div>
      )}
      {versions.isPending && <p className="muted">{t.common.loading}</p>}
      {versions.isError && <p className="error">{versions.error.message}</p>}
      {applied.length > 0 && (
        <>
          <h3>{m.versions}</h3>
          <p className="muted">{m.versionsHint}</p>
          <div className="table-scroll">
            <table className="summary-table">
              <thead>
                <tr>
                  <th>{m.version}</th>
                  <th>{m.when}</th>
                  <th>{m.by}</th>
                  <th>{m.changesColumn}</th>
                  <th aria-label={m.download} />
                </tr>
              </thead>
              <tbody>
                {applied.map((v) => (
                  <tr key={v.id}>
                    <td>v{v.number}</td>
                    <td>{when(v.applied_at ?? v.uploaded_at)}</td>
                    <td>{v.uploaded_by ?? t.common.none}</td>
                    <td>{changeText(v.counts, false).length > 0 ? changeText(v.counts, false) : m.sameVersion}</td>
                    <td>
                      {v.has_package ? (
                        <a href={versionPackageUrl(deck.id, v.id)} download>
                          {m.download}
                        </a>
                      ) : (
                        <span className="muted">{m.notKept}</span>
                      )}
                    </td>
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

/** Upload a new version: applied at once, or checked first (nothing changes until it's applied). */
function VersionForm({ deck, onApplied }: { deck: Deck; onApplied: (v: Version) => void }) {
  const upload = useUploadVersion(deck.id);
  const [file, setFile] = useState<File | null>(null);
  const [rights, setRights] = useState(false);
  const [formKey, setFormKey] = useState(0);
  const m = useT().teaching;

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!file) return;
    const apply = (e.nativeEvent as SubmitEvent).submitter?.dataset.apply === "true";
    upload.mutate(
      { file, rights, apply },
      {
        onSuccess: (v) => {
          setFile(null);
          setRights(false);
          setFormKey((k) => k + 1);
          if (v.status === "applied") onApplied(v);
        },
      },
    );
  }

  const applying = upload.isPending && upload.variables?.apply;
  return (
    <form className="teaching-form" onSubmit={submit} key={formKey}>
      <PackageFields onFile={setFile} rights={rights} onRights={setRights} />
      <div className="actions">
        <button className="primary" type="submit" data-apply="true" disabled={!file || !rights || upload.isPending}>
          {applying ? m.applying : m.applyNow}
        </button>
        <button type="submit" data-apply="false" disabled={!file || !rights || upload.isPending}>
          {upload.isPending && !applying ? m.checking : m.check}
        </button>
      </div>
      {upload.isError && <p className="error">{upload.error.message}</p>}
    </form>
  );
}

function Preview(props: {
  deck: Deck;
  version: Version;
  apply: ReturnType<typeof useApplyVersion>;
  onApplied: (v: Version) => void;
}) {
  const { deck, version, apply, onApplied } = props;
  const cancel = useCancelVersion(deck.id);
  const t = useT();
  const m = t.teaching;
  const nf = useNumberFormat();
  const changeText = useChangeText();
  const changed = CHANGED.filter((k) => (version.counts[k] ?? 0) > 0);
  const busy = apply.isPending || cancel.isPending;

  return (
    <div className="version-preview" role="region" aria-label={m.previewTitle}>
      <p>
        <strong>{m.previewTitle}</strong>
      </p>
      <p className="muted">{m.previewNote}</p>
      <p>{changed.length === 0 ? m.sameVersion : changeText(version.counts, true)}</p>
      {version.overwritten_edits > 0 && <p className="warn-note">{m.overwritten(version.overwritten_edits)}</p>}
      {changed.map((k) => {
        const cards = version.cards[k] ?? [];
        const count = version.counts[k] ?? 0;
        return (
          <details key={k}>
            <summary>
              <strong>
                {m.changes[k]}: {nf.format(count)}
              </strong>{" "}
              <span className="muted">· {m.changeHints[k]}</span>
            </summary>
            <ul className="version-cards">
              {cards.map((c) => (
                <li key={c.uid}>
                  {k === "new" ? (
                    <span>{t.list.cardNumber(c.number)}</span>
                  ) : (
                    <Link to={`/questions/${c.uid}`}>{t.list.cardNumber(c.number)}</Link>
                  )}
                  <Markdown className="excerpt">{c.excerpt}</Markdown>
                </li>
              ))}
              {count > cards.length && <li className="muted">{m.more(count - cards.length)}</li>}
            </ul>
          </details>
        );
      })}
      <Warnings warnings={version.warnings} />
      <div className="actions">
        <button className="primary" type="button" disabled={busy} onClick={() => apply.mutate(version.id, { onSuccess: onApplied })}>
          {apply.isPending ? m.applying : m.apply}
        </button>
        <button type="button" disabled={busy} onClick={() => cancel.mutate(version.id)}>
          {t.common.cancel}
        </button>
      </div>
      {apply.isError && <p className="error">{apply.error.message}</p>}
      {cancel.isError && <p className="error">{cancel.error.message}</p>}
    </div>
  );
}

// --- students: the teacher's catalog -------------------------------------------------------------------------
/** `/teaching/students`: who has the teacher's catalog (every deck she owns, decks published later included) and
 * at which level; the teacher gives it here. Admins see every teacher's students and give access in the admin. */
export function TeachingStudentsPage() {
  const students = useTeachingStudents();
  const me = useMe();
  const add = useAddStudent();
  const [who, setWho] = useState("");
  const [level, setLevel] = useState<Level>(1);
  const [until, setUntil] = useState("");
  const t = useT();
  const m = t.teaching;
  const locale = useLocale();
  const date = (iso: string) => new Date(iso).toLocaleDateString(locale);
  const isOwner = me.data?.role === "owner";
  const showTeacher = !!students.data?.some((s) => s.teacher);

  function submit(e: FormEvent) {
    e.preventDefault();
    add.mutate(
      { student: who.trim(), level, expires_at: until || null },
      { onSuccess: () => (setWho(""), setLevel(1), setUntil("")) },
    );
  }

  return (
    <div className="home teaching">
      <nav>
        <Link className="button" to="/teaching">
          {m.myDecks}
        </Link>
      </nav>
      <div>
        <h1>{m.studentsTitle}</h1>
        <p className="muted">{m.studentsIntro}</p>
      </div>
      {isOwner && (
        <Section title={m.give}>
          <form className="teaching-form row" onSubmit={submit}>
            <label className="field grow">
              <span>{m.student}</span>
              <input type="text" value={who} required maxLength={254} onChange={(e) => setWho(e.target.value)} />
            </label>
            <label className="field">
              <span>{m.level}</span>
              <select value={level} onChange={(e) => setLevel(Number(e.target.value) as Level)}>
                {LEVELS.map((l) => (
                  <option key={l} value={l}>
                    {m.levels[l]}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>{m.until}</span>
              <input type="date" value={until} onChange={(e) => setUntil(e.target.value)} />
            </label>
            <button className="primary" type="submit" disabled={!who.trim() || add.isPending}>
              {m.give}
            </button>
          </form>
          <p className="muted">{m.levelHints[level]}</p>
          {add.isError && <p className="error">{add.error.message}</p>}
          {add.data && !add.isPending && <p role="status">{m.given(add.data.name, m.levels[add.data.level])}</p>}
        </Section>
      )}
      <Section title={m.students(students.data?.length ?? 0)}>
        {!isOwner && me.data && <p className="muted">{m.adminGives}</p>}
        {students.isPending && <p className="muted">{t.common.loading}</p>}
        {students.isError && <p className="error">{students.error.message}</p>}
        {students.data?.length === 0 && <p className="muted">{m.noStudents}</p>}
        {!!students.data?.length && (
          <div className="table-scroll">
            <table className="summary-table">
              <thead>
                <tr>
                  <th>{m.studentColumn}</th>
                  {showTeacher && <th>{m.teacherColumn}</th>}
                  <th>{m.level}</th>
                  <th>{m.since}</th>
                  <th>{m.untilShort}</th>
                </tr>
              </thead>
              <tbody>
                {students.data.map((s) => (
                  <tr key={`${s.username} ${s.teacher ?? ""}`}>
                    <td>
                      {s.name} <span className="muted">@{s.username}</span>
                    </td>
                    {showTeacher && <td>{s.teacher}</td>}
                    <td>{m.levels[s.level]}</td>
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
    </div>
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
