/** One question while browsing: read it, answer, rate. Counts for the schedule exactly like a study session. */
import { type ReactNode } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import type { Schemas } from "../api/client";
import { useQuestion } from "../api/hooks";
import { Explanation } from "../components/Explanation";
import { EditableQuestion } from "../components/QuestionEditor";
import { QuestionSolver } from "../components/QuestionSolver";
import { useLocale, useName, useT } from "../lib/lang";

export function QuestionPage() {
  const { uid = "" } = useParams();
  return <QuestionView key={uid} uid={uid} />; // fresh state for every question
}

function QuestionView({ uid }: { uid: string }) {
  const question = useQuestion(uid);
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const listQuery = params.toString() ? `?${params}` : "";
  const t = useT();

  if (question.isPending) return <p className="muted">{t.common.loading}</p>;
  if (question.isError) return <p className="error">{question.error.message}</p>;
  const q = question.data;

  return (
    <article className="question-page">
      <nav className="question-nav" aria-label={t.question.navigation}>
        <Link className="button" to={`${q.flashcard ? "/flashcards" : "/exams"}${listQuery}`}>
          {q.flashcard ? (listQuery ? t.question.allCards : t.question.decks) : t.question.allQuestions}
        </Link>
        <span className="spacer" />
        <div className="pager-buttons">
          <NavButton uid={q.previous_uid} query={listQuery} label={t.question.previousLabel}>
            {t.question.previous}
          </NavButton>
          <NavButton uid={q.next_uid} query={listQuery} label={t.question.nextLabel}>
            {t.question.next}
          </NavButton>
        </div>
      </nav>
      <QuestionHeader q={q} />
      <EditableQuestion q={q}>
        <QuestionSolver
          q={q}
          onDone={q.next_uid ? () => navigate(`/questions/${q.next_uid}${listQuery}`) : undefined}
          continueLabel={t.question.nextQuestion}
        />
      </EditableQuestion>
      {/* a flashcard's explanation opens after answering, above the rating (QuestionSolver) */}
      {!q.flashcard && <Explanation q={q} />}
    </article>
  );
}

/** Previous/next in the edition; rendered disabled at the ends so the buttons don't jump around. */
function NavButton({ uid, query, label, children }: { uid: string | null; query: string; label: string; children: ReactNode }) {
  if (!uid)
    return (
      <span className="button disabled" aria-disabled="true">
        {children}
      </span>
    );
  return (
    <Link className="button" to={`/questions/${uid}${query}`} aria-label={`${label} (${uid})`} title={uid}>
      {children}
    </Link>
  );
}

export function QuestionHeader({ q, extra }: { q: Schemas["QuestionDetail"]; extra?: ReactNode }) {
  const name = useName();
  const t = useT();
  const locale = useLocale();
  return (
    <header className="question-head">
      <h1>
        {q.edition_title || `${q.exam_title} ${q.edition}`} · {t.question.title(q.flashcard, q.number)}
      </h1>
      <div className="tags">
        {extra}
        {q.board && (
          <span className="tag board" title={q.board.full_name || q.board.name}>
            {q.board.name}
          </span>
        )}
        {q.subject ? (
          <span className="tag" title={q.subject.id}>
            {name(q.subject.course_names)} › {name(q.subject.names)}
          </span>
        ) : (
          <span className="tag secondary" title={t.common.noSubject}>–</span>
        )}
        {q.secondary_subjects.map((s) => (
          <span key={s.id} className="tag secondary" title={s.id}>
            + {name(s.names)}
          </span>
        ))}
        {q.group && <span className="tag">{t.question.sharedContext}</span>}
        {q.annulled && <span className="tag warn">{t.question.annulled}</span>}
        {q.deck_in_revision && (
          <span className="tag warn" title={t.decks.inRevisionHint}>
            {t.decks.inRevision}
          </span>
        )}
        {q.answer_changed_at && (
          <span
            className="tag warn"
            title={t.question.answerChangedHint(new Date(q.answer_changed_at).toLocaleDateString(locale))}
          >
            {t.question.answerChanged}
          </span>
        )}
        {q.record?.repeat && <span className="tag">{t.question.inRepeatQueue}</span>}
        {!!q.record?.times_seen && (
          <span className="muted">{t.question.answered(q.record.times_seen, !!q.record.last_correct)}</span>
        )}
      </div>
    </header>
  );
}
