/**
 * The home page ("/"): today (what's waiting, the daily goal, the next exam), activity (streak, the last 7 days,
 * a half-year calendar), the next 7 days of reviews, progress per subject (exams) and per deck (flashcards), and
 * weak spots. One request (/api/study/home) plus the per-subject progress (/api/study/progress, filtered by exam).
 *
 * Charts follow the dataviz rules: thin marks, a legend for two series, values on hover and in a table view.
 * Their colors are CSS tokens (--series-*, --ord-*, --heat-*) validated for light and dark (styles.css).
 */
import { useCallback, useMemo, useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router";
import type { Schemas } from "../api/client";
import { useExams, useHome, useMe, useProgress, useStartSession, useTaxonomy, type QuestionFilters } from "../api/hooks";
import { useName } from "../lib/lang";
import { useAvailableSections } from "../lib/sections";
import { calendarWeeks, delta, pct, shortDate, type Cell } from "../lib/stats";
import { useSubjectIndex } from "../lib/taxonomy";
import { formatDue } from "../lib/time";

type Home = Schemas["HomeOut"];
const nf = new Intl.NumberFormat();

export function HomePage() {
  const home = useHome();
  const { data: me } = useMe();
  const sections = useAvailableSections();
  if (home.isPending || !sections) return <p className="muted">Loading…</p>;
  if (home.isError) return <p className="error">{home.error.message}</p>;
  const h = home.data;
  const hasExams = sections.includes("question");
  const hasCards = sections.includes("flashcard");
  return (
    <div className="home">
      <h1>Hi, {me?.display_name}</h1>
      {!hasExams && !hasCards ? (
        <div className="card empty">
          <p>
            <strong>Nothing to study yet.</strong> Once you're given access to a deck or an exam, it shows up here.
          </p>
        </div>
      ) : (
        <>
          <Today h={h} hasExams={hasExams} hasCards={hasCards} />
          <Activity h={h} />
          <Forecast days={h.forecast} hasExams={hasExams} hasCards={hasCards} />
          {hasExams && <ExamProgress />}
          {hasCards && <DeckProgress decks={h.decks} />}
          <WeakSpots h={h} />
        </>
      )}
    </div>
  );
}

function Section({ title, aside, children }: { title: string; aside?: ReactNode; children: ReactNode }) {
  return (
    <section className="card home-card">
      <header>
        <h2>{title}</h2>
        {aside}
      </header>
      {children}
    </section>
  );
}

function Tile({ label, value, note }: { label: string; value: ReactNode; note?: ReactNode }) {
  return (
    <div className="tile">
      <span className="tile-label">{label}</span>
      <span className="tile-value">{value}</span>
      {note && <span className="tile-note muted">{note}</span>}
    </div>
  );
}

/** A thin meter: `value` of `max`, the track a lighter step of the same hue. */
function Meter({ value, max, label }: { value: number; max: number; label: string }) {
  const share = max > 0 ? Math.min(1, value / max) : 0;
  return (
    <div className="meter" role="meter" aria-valuemin={0} aria-valuemax={max} aria-valuenow={value} aria-label={label}>
      <div style={{ width: `${share * 100}%` }} />
    </div>
  );
}

// --- today ---------------------------------------------------------------------------------------------
function Today({ h, hasExams, hasCards }: { h: Home; hasExams: boolean; hasCards: boolean }) {
  const t = h.today;
  const start = useStartSession();
  const navigate = useNavigate();
  const study = (filters: QuestionFilters) => start.mutate(filters, { onSuccess: (s) => navigate(`/study/${s.id}`) });
  const exam = h.next_exam;
  return (
    <Section title="Today">
      <div className="goal">
        {t.daily_goal ? (
          <>
            <p>
              <strong>{nf.format(t.answered)}</strong> of {nf.format(t.daily_goal)} answers today
              {t.answered >= t.daily_goal && " · goal reached"}
            </p>
            <Meter value={t.answered} max={t.daily_goal} label="Daily goal" />
          </>
        ) : (
          <p>
            <strong>{nf.format(t.answered)}</strong> answers today ({pct(t.correct, t.answered)} right).{" "}
            <Link to="/account">Set a daily goal</Link>
          </p>
        )}
        {exam && (
          <p className="countdown">
            <strong>{exam.name}</strong> in {exam.days === 0 ? "less than a day" : `${nf.format(exam.days)} day${exam.days === 1 ? "" : "s"}`}{" "}
            <span className="muted">({shortDate(exam.date, { day: "numeric", month: "short", year: "numeric" })})</span>
          </p>
        )}
      </div>
      <div className="tiles">
        {hasExams && (
          <>
            <Tile label="Subjects to review" value={nf.format(t.due_subjects)} />
            <Tile label="Repeat queue" value={nf.format(t.repeat)} />
            <Tile label="New questions" value={nf.format(t.new_questions)} />
          </>
        )}
        {hasCards && (
          <>
            <Tile label="Flashcards due" value={nf.format(t.due_flashcards)} />
            <Tile label="New flashcards" value={nf.format(t.new_flashcards)} />
          </>
        )}
      </div>
      <div className="actions">
        {hasExams && (
          <button className="primary" disabled={start.isPending} onClick={() => study({ type: "question" })}>
            Study exams
          </button>
        )}
        {hasCards && (
          <button className={hasExams ? "" : "primary"} disabled={start.isPending} onClick={() => study({ type: "flashcard" })}>
            Review flashcards
          </button>
        )}
        {start.isError && <span className="error">{start.error.message}</span>}
      </div>
    </Section>
  );
}

// --- activity ------------------------------------------------------------------------------------------
function Activity({ h }: { h: Home }) {
  const a = h.activity;
  const w = h.week;
  const p = h.previous_week;
  return (
    <Section title="Activity">
      <div className="tiles">
        <Tile label="Streak" value={`${a.streak} day${a.streak === 1 ? "" : "s"}`} note={`Longest: ${a.longest_streak}`} />
        <Tile label="Answers, last 7 days" value={nf.format(w.answers)} note={`${delta(w.answers, p.answers)} vs the 7 before`} />
        <Tile label="Right, last 7 days" value={pct(w.correct, w.answers)} note={`${pct(p.correct, p.answers)} the 7 before`} />
        <Tile label="Time, last 7 days" value={formatMinutes(w.minutes)} note={`${formatMinutes(p.minutes)} the 7 before`} />
      </div>
      <Calendar start={a.start} today={a.today} days={a.days} />
    </Section>
  );
}

function formatMinutes(minutes: number): string {
  return minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

function Calendar({ start, today, days }: { start: string; today: string; days: Schemas["DayOut"][] }) {
  const weeks = useMemo(() => calendarWeeks(start, today, days), [start, today, days]);
  const [hovered, setHovered] = useState<Cell | null>(null);
  const describe = (c: Cell) =>
    `${shortDate(c.date, { weekday: "short", day: "numeric", month: "short" })}: ${c.answers ? `${nf.format(c.answers)} answers, ${nf.format(c.correct)} right` : "no answers"}`;
  // a month label above the first week that starts in it
  const months = weeks.map((week, i) => {
    const first = week.find((c) => c)?.date;
    const prev = i > 0 ? weeks[i - 1].find((c) => c)?.date : undefined;
    return first && (!prev || first.slice(5, 7) !== prev.slice(5, 7)) ? shortDate(first, { month: "short" }) : "";
  });
  const total = days.reduce((n, d) => n + d.answers, 0);
  // on a narrow screen the calendar scrolls: start at the latest weeks
  const scrollToToday = useCallback((el: HTMLDivElement | null) => {
    if (el) el.scrollLeft = el.scrollWidth;
  }, []);
  return (
    <div className="calendar">
      <div className="calendar-scroll" ref={scrollToToday}>
        <div className="calendar-grid" role="img"
          aria-label={`Answers per day since ${shortDate(start)}: ${nf.format(total)} in ${days.length} days. The table below has each day.`}
          onMouseLeave={() => setHovered(null)}>
          <div className="calendar-weekdays" aria-hidden>
            <span />
            {WEEKDAYS.map((d, i) => <span key={d}>{i % 2 ? d : ""}</span>)}
          </div>
          {weeks.map((week, i) => (
            <div key={i} className="calendar-week">
              <span className="calendar-month" aria-hidden>{months[i]}</span>
              {week.map((c, j) =>
                c ? (
                  <span key={j} className={`cell heat-${c.level}${hovered?.date === c.date ? " hover" : ""}`}
                    onMouseEnter={() => setHovered(c)} />
                ) : (
                  <span key={j} className="cell blank" />
                ),
              )}
            </div>
          ))}
        </div>
      </div>
      <div className="calendar-foot">
        <span className="muted readout" aria-live="polite">{hovered ? describe(hovered) : "Point at a day to see it."}</span>
        <span className="heat-legend muted" aria-hidden>
          Fewer {[0, 1, 2, 3, 4].map((l) => <span key={l} className={`cell heat-${l}`} />)} More
        </span>
      </div>
      <details className="table-view">
        <summary>Days as a table</summary>
        {days.length ? (
          <table className="summary-table">
            <thead><tr><th>Day</th><th>Answers</th><th>Right</th></tr></thead>
            <tbody>
              {[...days].reverse().map((d) => (
                <tr key={d.date}>
                  <td>{shortDate(d.date, { weekday: "short", day: "numeric", month: "short", year: "numeric" })}</td>
                  <td>{nf.format(d.answers)}</td>
                  <td>{pct(d.correct, d.answers)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="muted">No answers yet.</p>
        )}
      </details>
    </div>
  );
}

// --- the next 7 days -------------------------------------------------------------------------------------
function Forecast({ days, hasExams, hasCards }: { days: Schemas["ForecastDay"][]; hasExams: boolean; hasCards: boolean }) {
  const series = [
    ...(hasExams ? [{ key: "subjects" as const, label: "Subjects", className: "series-1" }] : []),
    ...(hasCards ? [{ key: "flashcards" as const, label: "Flashcards", className: "series-2" }] : []),
  ];
  const totals = days.map((d) => series.reduce((n, s) => n + d[s.key], 0));
  const max = Math.max(1, ...totals);
  const [hovered, setHovered] = useState<number | null>(null);
  const dayLabel = (i: number) => (i === 0 ? "Today" : shortDate(days[i].date, { weekday: "short" }));
  const describe = (i: number) =>
    `${i === 0 ? "Today (overdue included)" : shortDate(days[i].date, { weekday: "long", day: "numeric", month: "short" })}: ` +
    series.map((s) => `${nf.format(days[i][s.key])} ${s.label.toLowerCase()}`).join(", ");
  return (
    <Section
      title="Next 7 days"
      aside={series.length > 1 && (
        <span className="legend">
          {series.map((s) => <span key={s.key}><i className={`swatch ${s.className}`} />{s.label}</span>)}
        </span>
      )}
    >
      <p className="muted">
        Reviews coming up{series.length === 1 ? ` (${series[0].label.toLowerCase()})` : ""}: a subject review is one exam
        question of that subject.
      </p>
      <div className="columns" onMouseLeave={() => setHovered(null)} role="img"
        aria-label={days.map((_, i) => describe(i)).join("; ")}>
        {days.map((d, i) => (
          <div key={d.date} className={`column-slot${hovered === i ? " hover" : ""}`} onMouseEnter={() => setHovered(i)}>
            <span className="column-value">{totals[i] ? nf.format(totals[i]) : ""}</span>
            <div className="column" style={{ height: `${(totals[i] / max) * 110}px` }}>
              {[...series].reverse().map((s) =>
                d[s.key] ? <div key={s.key} className={s.className} style={{ flexGrow: d[s.key] }} /> : null,
              )}
            </div>
            <span className="column-label">{dayLabel(i)}</span>
          </div>
        ))}
      </div>
      <p className="muted readout" aria-hidden>{hovered !== null ? describe(hovered) : "Point at a day to see it."}</p>
    </Section>
  );
}

// --- progress: exams -----------------------------------------------------------------------------------
type Row = Schemas["SubjectProgress"];
type Totals = { questions: number; seen: number; answers: number; correct: number; recall: number[] };

function sum(rows: Row[]): Totals {
  return rows.reduce<Totals>(
    (t, r) => ({
      questions: t.questions + r.questions,
      seen: t.seen + r.seen,
      answers: t.answers + r.answers,
      correct: t.correct + r.correct,
      recall: r.retrievability === null ? t.recall : [...t.recall, r.retrievability],
    }),
    { questions: 0, seen: 0, answers: 0, correct: 0, recall: [] },
  );
}

function recallText(values: number[]): string {
  return values.length ? `${Math.round((values.reduce((a, b) => a + b, 0) / values.length) * 100)}%` : "–";
}

function ExamProgress() {
  const exams = useExams();
  const [exam, setExam] = useState("");
  const progress = useProgress(exam || undefined);
  const taxonomy = useTaxonomy("question");
  const name = useName();
  const questionExams = exams.data?.filter((e) => e.item_type === "question") ?? [];
  const bySubject = useMemo(() => new Map((progress.data ?? []).map((r) => [r.subject_id, r])), [progress.data]);

  const fields = (taxonomy.data ?? [])
    .map((f) => ({
      ...f,
      courses: f.courses
        .map((c) => ({ ...c, rows: c.subjects.flatMap((s) => (bySubject.has(s.id) ? [{ subject: s, row: bySubject.get(s.id)! }] : [])) }))
        .filter((c) => c.rows.length),
    }))
    .filter((f) => f.courses.length);

  return (
    <Section
      title="Progress: exams"
      aside={questionExams.length > 1 && (
        <select value={exam} onChange={(e) => setExam(e.target.value)} aria-label="Exam">
          <option value="">All exams</option>
          {questionExams.map((e) => <option key={e.slug} value={e.slug}>{e.title}</option>)}
        </select>
      )}
    >
      <p className="muted">
        Seen: questions answered at least once. Recall: how likely you are to remember the subject now (from your
        reviews; the same in every exam).
      </p>
      <div className={`progress-tree${progress.isPlaceholderData ? " refreshing" : ""}`}>
        <div className="progress-row head" aria-hidden>
          <span>Subject</span><span>Seen</span><span>Right</span><span>Recall</span>
        </div>
        {fields.map((f) => {
          const ft = sum(f.courses.flatMap((c) => c.rows.map((r) => r.row)));
          return (
            <details key={f.id} className="progress-field">
              <summary className="progress-row">
                <ProgressCells label={name(f.names)} t={ft} />
              </summary>
              {f.courses.map((c) => {
                const ct = sum(c.rows.map((r) => r.row));
                return (
                  <details key={c.id} className="progress-course">
                    <summary className="progress-row">
                      <ProgressCells label={name(c.names)} t={ct} />
                    </summary>
                    {c.rows.map(({ subject, row }) => (
                      <div key={subject.id} className="progress-row subject">
                        <ProgressCells
                          label={<Link to={`/exams?subject=${encodeURIComponent(subject.id)}${exam ? `&exam=${exam}` : ""}`}>{name(subject.names)}</Link>}
                          t={sum([row])}
                          due={row.due}
                        />
                      </div>
                    ))}
                  </details>
                );
              })}
            </details>
          );
        })}
        {!fields.length && <p className="muted">No labeled questions here yet.</p>}
      </div>
    </Section>
  );
}

function ProgressCells({ label, t, due }: { label: ReactNode; t: Totals; due?: string | null }) {
  return (
    <>
      <span className="progress-label">{label}</span>
      <span className="progress-seen">
        <Meter value={t.seen} max={t.questions} label="Questions seen" />
        <small className="muted">{nf.format(t.seen)}/{nf.format(t.questions)}</small>
      </span>
      <span>{pct(t.correct, t.answers)}</span>
      <span title={due ? `Next review ${formatDue(due)}` : undefined}>{recallText(t.recall)}</span>
    </>
  );
}

// --- progress: flashcards ------------------------------------------------------------------------------
function DeckProgress({ decks }: { decks: Schemas["DeckOut"][] }) {
  const parts = [
    { key: "learned" as const, label: "Learned", className: "ord-3" },
    { key: "in_learning" as const, label: "Learning", className: "ord-2" },
    { key: "new" as const, label: "New", className: "ord-1" },
  ];
  return (
    <Section
      title="Progress: flashcards"
      aside={
        <span className="legend">
          {parts.map((p) => <span key={p.key}><i className={`swatch ${p.className}`} />{p.label}</span>)}
        </span>
      }
    >
      <ul className="deck-progress">
        {decks.map((d) => (
          <li key={`${d.exam}/${d.edition}`}>
            <div className="deck-progress-head">
              <Link to={`/flashcards?exam=${d.exam}&edition=${encodeURIComponent(d.edition)}`}>{d.title}</Link>
              <span className="muted">{d.due ? `${nf.format(d.due)} due` : "nothing due"}</span>
            </div>
            <div className="segmented-bar" role="img"
              aria-label={`${d.title}: ${parts.map((p) => `${nf.format(d[p.key])} ${p.label.toLowerCase()}`).join(", ")} of ${nf.format(d.cards)} cards`}>
              {parts.map((p) => d[p.key] ? (
                <span key={p.key} className={p.className} style={{ flexGrow: d[p.key] }}
                  title={`${p.label}: ${nf.format(d[p.key])} (${pct(d[p.key], d.cards)})`} />
              ) : null)}
            </div>
            <small className="muted">
              {parts.map((p) => `${nf.format(d[p.key])} ${p.label.toLowerCase()}`).join(" · ")} of {nf.format(d.cards)}
            </small>
          </li>
        ))}
      </ul>
    </Section>
  );
}

// --- weak spots ------------------------------------------------------------------------------------------
function WeakSpots({ h }: { h: Home }) {
  const subjects = useSubjectIndex();
  const name = useName();
  return (
    <Section title="Weak spots">
      {h.weak.length ? (
        <>
          <p className="muted">Subjects you got wrong most often in the last 90 days (at least 5 answers).</p>
          <ul className="weak-list">
            {h.weak.map((w) => {
              const info = subjects.get(w.subject_id);
              return (
                <li key={`${w.item_type}/${w.subject_id}`}>
                  <div>
                    <strong>{info ? name(info.names) : w.subject_id}</strong>
                    {info && <small className="muted"> {name(info.courseNames)}</small>}
                  </div>
                  <span>{nf.format(w.correct)} of {nf.format(w.answers)} right ({pct(w.correct, w.answers)})</span>
                  {w.item_type === "question" ? (
                    <Link to={`/exams?subject=${encodeURIComponent(w.subject_id)}&status=wrong`}>Answered wrong</Link>
                  ) : (
                    <Link to="/flashcards">Flashcards</Link>
                  )}
                </li>
              );
            })}
          </ul>
        </>
      ) : (
        <p className="muted">Nothing stands out yet: weak spots show up after at least 5 answers in a subject.</p>
      )}
      {h.flagged > 0 && (
        <p>
          <Link to="/exams?status=flagged">{nf.format(h.flagged)} flagged question{h.flagged === 1 ? "" : "s"}</Link>
        </p>
      )}
    </Section>
  );
}
