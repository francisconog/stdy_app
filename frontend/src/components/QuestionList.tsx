/** A page of questions or flashcards with their status, and the pager; shared by the Exams and Flashcards
 * sections. Rows link to the item, keeping the list's URL query so "back" returns to the same list. */
import { Link } from "react-router";
import type { QuestionFilters } from "../api/hooks";
import { useQuestions } from "../api/hooks";
import { useName, useT } from "../lib/lang";
import { useSubjectIndex } from "../lib/taxonomy";
import { Markdown } from "./Markdown";

export const PAGE_SIZE = 20;

export function QuestionList({
  filters,
  page,
  listQuery,
  onPage,
  noun,
}: {
  filters: QuestionFilters;
  page: number;
  /** The list page's URL query, carried to the item page and back. */
  listQuery: string;
  onPage: (page: number) => void;
  noun: "question" | "card";
}) {
  const questions = useQuestions({ ...filters, page });
  const subjects = useSubjectIndex();
  const name = useName();
  const t = useT();
  const total = questions.data?.count ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <>
      {questions.isError && <p className="error">{questions.error.message}</p>}
      <p className="muted">
        {questions.isPending ? t.common.loading : t.list.count(total, noun)}
        {questions.isFetching && !questions.isPending && t.list.updating}
      </p>
      <ol className="question-list">
        {questions.data?.items.map((q) => (
          <li key={q.uid}>
            <Link to={`/questions/${q.uid}${listQuery ? `?${listQuery}` : ""}`} className="card question-row">
              <div className="row-head">
                <strong>
                  {q.edition_title || `${q.exam_title} ${q.edition}`} · {noun === "card" ? t.list.cardNumber(q.number) : t.list.questionNumber(q.number)}
                </strong>
                {q.subject_id ? (
                  <span className="tag">{name(subjects.get(q.subject_id)?.names)}</span>
                ) : (
                  <span className="tag secondary" title={t.common.noSubject}>
                    –
                  </span>
                )}
                {q.has_figures && <span className="tag">{t.list.figure}</span>}
                {q.annulled && <span className="tag warn">{t.list.annulled}</span>}
                <span className="spacer" />
                <Status timesSeen={q.times_seen} lastCorrect={q.last_correct} />
              </div>
              <Markdown className="excerpt">{q.excerpt}</Markdown>
            </Link>
          </li>
        ))}
      </ol>
      {total > PAGE_SIZE && (
        <nav className="pager">
          <button disabled={page <= 1} onClick={() => onPage(page - 1)}>
            {t.list.previous}
          </button>
          <span className="muted">{t.list.page(page, pages)}</span>
          <button disabled={page >= pages} onClick={() => onPage(page + 1)}>
            {t.list.next}
          </button>
        </nav>
      )}
    </>
  );
}

function Status({ timesSeen, lastCorrect }: { timesSeen: number; lastCorrect: boolean | null }) {
  const t = useT();
  if (!timesSeen) return <span className="status unseen">{t.list.new}</span>;
  const mark = lastCorrect === true ? "✓" : lastCorrect === false ? "✗" : "–";
  const cls = lastCorrect === true ? "ok" : lastCorrect === false ? "bad" : "";
  return (
    <span className={`status ${cls}`} title={t.list.answeredTimes(timesSeen)}>
      {mark} {timesSeen}×
    </span>
  );
}
