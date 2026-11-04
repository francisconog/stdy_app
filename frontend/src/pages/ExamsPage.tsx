/**
 * The Exams section (exam questions: POSCOMP, GRE, ...): choose filters, then either start a study session
 * (questions served one at a time, see StudyPage) or browse the matching questions as a list. Flashcards live
 * in their own section (FlashcardsPage). Filters and the list view live in the URL (shareable, the back button
 * works).
 */
import { useMemo, useState, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { FILTER_KEYS, useExams, useOverview, useStartSession, useTaxonomy, type QuestionFilters } from "../api/hooks";
import { QuestionList } from "../components/QuestionList";
import { useName } from "../lib/lang";
import { useRememberSection } from "../lib/sections";

export function ExamsPage() {
  useRememberSection("question");
  const [params, setParams] = useSearchParams();
  const filters: QuestionFilters = {
    ...Object.fromEntries(FILTER_KEYS.flatMap((k) => (params.get(k) ? [[k, params.get(k)!]] : []))),
    type: "question",
  };
  const page = Number(params.get("page") ?? 1);
  const browsing = params.get("view") === "list";
  const overview = useOverview(filters);
  const start = useStartSession();
  const navigate = useNavigate();
  const exams = useExams();
  const taxonomy = useTaxonomy("question");
  const name = useName();
  const [search, setSearch] = useState(filters.q ?? "");

  /** Set one filter, clearing the ones that depend on it, and go back to page 1. */
  function set(key: (typeof FILTER_KEYS)[number], value: string) {
    const next = new URLSearchParams(params);
    const dependents: Record<string, string[]> = {
      board: ["exam", "edition"],
      exam: ["edition"],
      field: ["course", "subject"],
      course: ["subject"],
    };
    for (const k of [key, ...(dependents[key] ?? []), "page"]) next.delete(k);
    if (value) next.set(key, value);
    setParams(next);
  }

  function setBrowsing(on: boolean) {
    const next = new URLSearchParams(params);
    if (on) next.set("view", "list");
    else next.delete("view");
    next.delete("page");
    setParams(next);
  }

  function goTo(p: number) {
    const next = new URLSearchParams(params);
    next.set("page", String(p));
    setParams(next);
    window.scrollTo(0, 0);
  }

  const questionExams = exams.data?.filter((e) => e.item_type === "question") ?? [];
  // boards of the editions the user can see (an edition may have its own board)
  const boards = [
    ...new Map(questionExams.flatMap((e) => e.editions.flatMap((ed) => (ed.board ? [[ed.board.slug, ed.board]] : [])))).values(),
  ].sort((a, b) => a.name.localeCompare(b.name));
  const examList = filters.board
    ? questionExams.filter((e) => e.editions.some((ed) => ed.board?.slug === filters.board))
    : questionExams;
  const exam = examList.find((e) => e.slug === filters.exam);
  const editions = exam?.editions.filter((ed) => !filters.board || ed.board?.slug === filters.board);
  const field = taxonomy.data?.find((f) => f.id === filters.field);
  const course = field?.courses.find((c) => c.id === filters.course);

  const fieldOptions = useMemo(
    () =>
      (taxonomy.data ?? [])
        .map((f) => ({
          id: f.id,
          label: name(f.names),
          count: f.courses.reduce((n, c) => n + c.subjects.reduce((m, s) => m + s.question_count, 0), 0),
        }))
        .filter((f) => f.count > 0),
    [taxonomy.data, name],
  );

  return (
    <div className="questions-page">
      <section className="filters card">
        {boards.length > 1 && (
          <select value={filters.board ?? ""} onChange={(e) => set("board", e.target.value)} aria-label="Exam board">
            <option value="">All boards</option>
            {boards.map((b) => (
              <option key={b.slug} value={b.slug} title={b.full_name}>
                {b.name}
              </option>
            ))}
          </select>
        )}
        <select value={filters.exam ?? ""} onChange={(e) => set("exam", e.target.value)}>
          <option value="">All exams</option>
          {examList.map((e) => (
            <option key={e.slug} value={e.slug}>
              {e.title}
              {e.board && e.board.name !== e.title ? ` (${e.board.name})` : ""}
            </option>
          ))}
        </select>
        <select value={filters.edition ?? ""} onChange={(e) => set("edition", e.target.value)} disabled={!exam}>
          <option value="">All editions</option>
          {editions?.map((ed) => (
            <option key={ed.edition} value={ed.edition}>
              {ed.title || ed.edition} ({ed.question_count})
            </option>
          ))}
        </select>
        <select value={filters.field ?? ""} onChange={(e) => set("field", e.target.value)}>
          <option value="">All fields</option>
          {fieldOptions.map((f) => (
            <option key={f.id} value={f.id}>
              {f.label} ({f.count})
            </option>
          ))}
        </select>
        <select value={filters.course ?? ""} onChange={(e) => set("course", e.target.value)} disabled={!field}>
          <option value="">All courses</option>
          {field?.courses
            .filter((c) => c.subjects.some((s) => s.question_count))
            .map((c) => (
              <option key={c.id} value={c.id}>
                {name(c.names)}
              </option>
            ))}
        </select>
        <select value={filters.subject ?? ""} onChange={(e) => set("subject", e.target.value)} disabled={!course}>
          <option value="">All subjects</option>
          {course?.subjects
            .filter((s) => s.question_count)
            .map((s) => (
              <option key={s.id} value={s.id}>
                {name(s.names)} ({s.question_count})
              </option>
            ))}
        </select>
        <select value={filters.status ?? ""} onChange={(e) => set("status", e.target.value)}>
          <option value="">Any status</option>
          <option value="unseen">Not answered yet</option>
          <option value="seen">Answered</option>
          <option value="wrong">Last answer wrong</option>
          <option value="flagged">Flagged</option>
        </select>
        <form
          className="search"
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            set("q", search.trim());
          }}
        >
          <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search the statement…" />
        </form>
      </section>

      <section className="card study-panel">
        <div>
          <p className="study-count">
            {overview.data ? (
              <>
                <strong>{overview.data.questions}</strong> question{overview.data.questions === 1 ? "" : "s"} to study
              </>
            ) : (
              "Counting…"
            )}
          </p>
          {overview.data && (
            <p className="muted">
              {overview.data.new} new · {overview.data.due_subjects} subject{overview.data.due_subjects === 1 ? "" : "s"} due
              for review
              {overview.data.repeat > 0 && ` · ${overview.data.repeat} in your repeat queue`}
            </p>
          )}
          {start.isError && <p className="error">{start.error.message}</p>}
        </div>
        <div className="study-actions">
          <button
            className="primary"
            disabled={!overview.data?.questions || start.isPending}
            onClick={() => start.mutate(filters, { onSuccess: (s) => navigate(`/study/${s.id}`) })}
          >
            {start.isPending ? "Starting…" : "Start studying"}
          </button>
          <button onClick={() => setBrowsing(!browsing)}>{browsing ? "Hide questions" : "Browse questions"}</button>
        </div>
      </section>

      {browsing && (
        <QuestionList filters={filters} page={page} listQuery={params.toString()} onPage={goTo} noun="question" />
      )}
    </div>
  );
}
