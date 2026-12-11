/**
 * The home page ("/"): today (what's waiting, the daily goal, the next exam), activity (streak, the last 7 days,
 * a half-year calendar), the next 7 days of reviews, progress per subject (exams) and per deck (flashcards), and
 * weak spots, and the material to continue reading. One request (/api/study/home) plus the per-subject progress (/api/study/progress, filtered by exam).
 *
 * Charts follow the dataviz rules: thin marks, a legend for two series, values on hover and in a table view.
 * Their colors are CSS tokens (--series-*, --ord-*, --heat-*) validated for light and dark (styles.css).
 */
import { useCallback, useMemo, useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router";
import type { Schemas } from "../api/client";
import { useExams, useHome, useMaterials, useMe, useProgress, useStartSession, useTaxonomy, type QuestionFilters } from "../api/hooks";
import { useLocale, useName, useNumberFormat, useT } from "../lib/lang";
import { nextRead } from "../lib/materials";
import { useAvailableSections } from "../lib/sections";
import { calendarWeeks, delta, pct, shortDate, type Cell } from "../lib/stats";
import { useSubjectIndex } from "../lib/taxonomy";
import { useTimeFormat } from "../lib/time";

type Home = Schemas["HomeOut"];
type Fmt = Intl.DateTimeFormatOptions;

/** Calendar dates in the current language. */
function useDate() {
  const locale = useLocale();
  return (iso: string, options?: Fmt) => shortDate(iso, options, locale);
}

export function HomePage() {
  const home = useHome();
  const { data: me } = useMe();
  const sections = useAvailableSections();
  const t = useT();
  if (home.isPending || !sections) return <p className="muted">{t.common.loading}</p>;
  if (home.isError) return <p className="error">{home.error.message}</p>;
  const h = home.data;
  const hasExams = sections.includes("question");
  const hasCards = sections.includes("flashcard");
  return (
    <div className="home">
      <h1>{t.home.hi(me?.display_name ?? "")}</h1>
      <ContinueReading />
      {!hasExams && !hasCards ? (
        <div className="card empty">
          <p>
            <strong>{t.home.nothing}</strong> {t.home.nothingMore}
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

export function Section({ title, aside, children }: { title: string; aside?: ReactNode; children: ReactNode }) {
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

export function Tile({ label, value, note }: { label: string; value: ReactNode; note?: ReactNode }) {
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

// --- reading ---------------------------------------------------------------------------------------------
/** The material last read (or one not started yet), with a link back to where the student stopped. */
function ContinueReading() {
  const materials = useMaterials();
  const t = useT();
  const m = t.materials;
  const next = nextRead(materials.data ?? []);
  if (!next) return null;
  return (
    <Section title={next.position ? m.continue : m.title}>
      <div className="continue-reading">
        <div>
          <strong>{next.title}</strong>
          <p className="muted">
            {m.by(next.teacher)} · {m.chapters(next.chapters)}
            {next.progress !== null && ` · ${m.progress(pct(next.progress, 1))}`}
          </p>
        </div>
        <Link className="button primary" to={`/materials/${next.id}`}>
          {next.position ? m.continue : m.start}
        </Link>
      </div>
    </Section>
  );
}

// --- today ---------------------------------------------------------------------------------------------
function Today({ h, hasExams, hasCards }: { h: Home; hasExams: boolean; hasCards: boolean }) {
  const t = h.today;
  const m = useT().home;
  const nf = useNumberFormat();
  const date = useDate();
  const start = useStartSession();
  const navigate = useNavigate();
  const study = (filters: QuestionFilters) => start.mutate(filters, { onSuccess: (s) => navigate(`/study/${s.id}`) });
  const exam = h.next_exam;
  return (
    <Section title={m.today}>
      <div className="goal">
        {t.daily_goal ? (
          <>
            <p>
              <strong>{nf.format(t.answered)}</strong>
              {m.ofGoal(nf.format(t.daily_goal))}
              {t.answered >= t.daily_goal && m.goalReached}
            </p>
            <Meter value={t.answered} max={t.daily_goal} label={m.dailyGoal} />
          </>
        ) : (
          <p>
            <strong>{nf.format(t.answered)}</strong>
            {m.answersToday(pct(t.correct, t.answered))}
            <Link to="/account">{m.setGoal}</Link>
          </p>
        )}
        {exam && (
          <p className="countdown">
            <strong>{exam.name}</strong>
            {m.examIn(exam.days, nf.format(exam.days))}{" "}
            <span className="muted">({date(exam.date, { day: "numeric", month: "short", year: "numeric" })})</span>
          </p>
        )}
      </div>
      <div className="tiles">
        {hasExams && (
          <>
            <Tile label={m.subjectsToReview} value={nf.format(t.due_subjects)} />
            <Tile label={m.repeatQueue} value={nf.format(t.repeat)} />
            <Tile label={m.newQuestions} value={nf.format(t.new_questions)} />
          </>
        )}
        {hasCards && (
          <>
            <Tile label={m.flashcardsDue} value={nf.format(t.due_flashcards)} />
            <Tile label={m.newFlashcards} value={nf.format(t.new_flashcards)} />
          </>
        )}
      </div>
      <div className="actions">
        {hasExams && (
          <button className="primary" disabled={start.isPending} onClick={() => study({ type: "question" })}>
            {m.studyExams}
          </button>
        )}
        {hasCards && (
          <Link className={hasExams ? "button" : "button primary"} to="/flashcards">
            {m.reviewFlashcards}
          </Link>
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
  const messages = useT();
  const m = messages.home;
  const nf = useNumberFormat();
  const minutes = (n: number) => (n < 60 ? messages.time.minutes(n) : messages.time.hoursMinutes(Math.floor(n / 60), n % 60));
  return (
    <Section title={m.activity}>
      <div className="tiles">
        <Tile label={m.streak} value={m.days(a.streak)} note={m.longest(a.longest_streak)} />
        <Tile label={m.answers7} value={nf.format(w.answers)} note={m.vsBefore(delta(w.answers, p.answers))} />
        <Tile label={m.right7} value={pct(w.correct, w.answers)} note={m.before(pct(p.correct, p.answers))} />
        <Tile label={m.time7} value={minutes(w.minutes)} note={m.before(minutes(p.minutes))} />
      </div>
      <Calendar start={a.start} today={a.today} days={a.days} />
    </Section>
  );
}

function Calendar({ start, today, days }: { start: string; today: string; days: Schemas["DayOut"][] }) {
  const weeks = useMemo(() => calendarWeeks(start, today, days), [start, today, days]);
  const [hovered, setHovered] = useState<Cell | null>(null);
  const m = useT().home;
  const nf = useNumberFormat();
  const date = useDate();
  const describe = (c: Cell) =>
    `${date(c.date, { weekday: "short", day: "numeric", month: "short" })}: ${c.answers ? m.dayAnswers(nf.format(c.answers), nf.format(c.correct)) : m.noAnswers}`;
  // a month label above the first week that starts in it
  const months = weeks.map((week, i) => {
    const first = week.find((c) => c)?.date;
    const prev = i > 0 ? weeks[i - 1].find((c) => c)?.date : undefined;
    return first && (!prev || first.slice(5, 7) !== prev.slice(5, 7)) ? date(first, { month: "short" }) : "";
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
          aria-label={m.calendarLabel(date(start), nf.format(total), days.length)}
          onMouseLeave={() => setHovered(null)}>
          <div className="calendar-weekdays" aria-hidden>
            <span />
            {m.weekdays.map((d, i) => <span key={d}>{i % 2 ? d : ""}</span>)}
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
        <span className="muted readout" aria-live="polite">{hovered ? describe(hovered) : m.pointAtDay}</span>
        <span className="heat-legend muted" aria-hidden>
          {m.fewer} {[0, 1, 2, 3, 4].map((l) => <span key={l} className={`cell heat-${l}`} />)} {m.more}
        </span>
      </div>
      <details className="table-view">
        <summary>{m.daysTable}</summary>
        {days.length ? (
          <table className="summary-table">
            <thead><tr><th>{m.day}</th><th>{m.answers}</th><th>{m.right}</th></tr></thead>
            <tbody>
              {[...days].reverse().map((d) => (
                <tr key={d.date}>
                  <td>{date(d.date, { weekday: "short", day: "numeric", month: "short", year: "numeric" })}</td>
                  <td>{nf.format(d.answers)}</td>
                  <td>{pct(d.correct, d.answers)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="muted">{m.noAnswersYet}</p>
        )}
      </details>
    </div>
  );
}

// --- the next 7 days -------------------------------------------------------------------------------------
function Forecast({ days, hasExams, hasCards }: { days: Schemas["ForecastDay"][]; hasExams: boolean; hasCards: boolean }) {
  const m = useT().home;
  const nf = useNumberFormat();
  const date = useDate();
  const series = [
    ...(hasExams ? [{ key: "subjects" as const, label: m.subjects, className: "series-1" }] : []),
    ...(hasCards ? [{ key: "flashcards" as const, label: m.flashcards, className: "series-2" }] : []),
  ];
  const totals = days.map((d) => series.reduce((n, s) => n + d[s.key], 0));
  const max = Math.max(1, ...totals);
  const [hovered, setHovered] = useState<number | null>(null);
  const dayLabel = (i: number) => (i === 0 ? m.todayShort : date(days[i].date, { weekday: "short" }));
  const describe = (i: number) =>
    `${i === 0 ? m.todayOverdue : date(days[i].date, { weekday: "long", day: "numeric", month: "short" })}: ` +
    series.map((s) => `${nf.format(days[i][s.key])} ${s.label.toLowerCase()}`).join(", ");
  return (
    <Section
      title={m.next7}
      aside={series.length > 1 && (
        <span className="legend">
          {series.map((s) => <span key={s.key}><i className={`swatch ${s.className}`} />{s.label}</span>)}
        </span>
      )}
    >
      <p className="muted">{m.upcoming(series.length === 1 ? series[0].label.toLowerCase() : null)}</p>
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
      <p className="muted readout" aria-hidden>{hovered !== null ? describe(hovered) : m.pointAtDay}</p>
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
  const t = useT();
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
      title={t.home.progressExams}
      aside={questionExams.length > 1 && (
        <select value={exam} onChange={(e) => setExam(e.target.value)} aria-label={t.account.exam}>
          <option value="">{t.filters.allExams}</option>
          {questionExams.map((e) => <option key={e.slug} value={e.slug}>{e.title}</option>)}
        </select>
      )}
    >
      <p className="muted">{t.home.progressIntro}</p>
      <div className={`progress-tree${progress.isPlaceholderData ? " refreshing" : ""}`}>
        <div className="progress-row head" aria-hidden>
          <span>{t.study.subject}</span><span>{t.home.seen}</span><span>{t.home.right}</span><span>{t.home.recall}</span>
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
        {!fields.length && (
          <p className="muted">{progress.isPending || taxonomy.isPending ? t.common.loading : t.home.noLabeled}</p>
        )}
      </div>
    </Section>
  );
}

function ProgressCells({ label, t, due }: { label: ReactNode; t: Totals; due?: string | null }) {
  const m = useT().home;
  const nf = useNumberFormat();
  const time = useTimeFormat();
  return (
    <>
      <span className="progress-label">{label}</span>
      <span className="progress-seen">
        <Meter value={t.seen} max={t.questions} label={m.questionsSeen} />
        <small className="muted">{nf.format(t.seen)}/{nf.format(t.questions)}</small>
      </span>
      <span>{pct(t.correct, t.answers)}</span>
      <span title={due ? m.nextReview(time.due(due)) : undefined}>{recallText(t.recall)}</span>
    </>
  );
}

// --- progress: flashcards ------------------------------------------------------------------------------
function DeckProgress({ decks }: { decks: Schemas["DeckOut"][] }) {
  const m = useT().home;
  const nf = useNumberFormat();
  const parts = [
    { key: "learned" as const, label: m.learned, className: "ord-3" },
    { key: "in_learning" as const, label: m.learningPart, className: "ord-2" },
    { key: "new" as const, label: m.newPart, className: "ord-1" },
  ];
  const partsText = (d: Schemas["DeckOut"], sep: string) =>
    parts.map((p) => `${nf.format(d[p.key])} ${p.label.toLowerCase()}`).join(sep);
  return (
    <Section
      title={m.progressCards}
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
              <span className="muted">{d.due ? m.due(nf.format(d.due)) : m.nothingDue}</span>
            </div>
            <div className="segmented-bar" role="img"
              aria-label={m.deckLabel(d.title, partsText(d, ", "), nf.format(d.cards))}>
              {parts.map((p) => d[p.key] ? (
                <span key={p.key} className={p.className} style={{ flexGrow: d[p.key] }}
                  title={`${p.label}: ${nf.format(d[p.key])} (${pct(d[p.key], d.cards)})`} />
              ) : null)}
            </div>
            <small className="muted">
              {m.ofCards(partsText(d, " · "), nf.format(d.cards))}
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
  const m = useT().home;
  const nf = useNumberFormat();
  return (
    <Section title={m.weak}>
      {h.weak.length ? (
        <>
          <p className="muted">{m.weakIntro}</p>
          <ul className="weak-list">
            {h.weak.map((w) => {
              const info = subjects.get(w.subject_id);
              return (
                <li key={`${w.item_type}/${w.subject_id}`}>
                  <div>
                    <strong>{info ? name(info.names) : w.subject_id}</strong>
                    {info && <small className="muted"> {name(info.courseNames)}</small>}
                  </div>
                  <span>{m.ofRight(nf.format(w.correct), nf.format(w.answers), pct(w.correct, w.answers))}</span>
                  {w.item_type === "question" ? (
                    <Link to={`/exams?subject=${encodeURIComponent(w.subject_id)}&status=wrong`}>{m.answeredWrong}</Link>
                  ) : (
                    <Link to="/flashcards">{m.flashcards}</Link>
                  )}
                </li>
              );
            })}
          </ul>
        </>
      ) : (
        <p className="muted">{m.weakNone}</p>
      )}
      {h.flagged > 0 && (
        <p>
          <Link to="/exams?status=flagged">{m.flagged(h.flagged, nf.format(h.flagged))}</Link>
        </p>
      )}
    </Section>
  );
}
