/** One question while browsing: read it, answer, rate. Counts for the schedule exactly like a study session. */
import { type ReactNode } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import type { Schemas } from "../api/client";
import { useQuestion } from "../api/hooks";
import { Explanation } from "../components/Explanation";
import { Markdown } from "../components/Markdown";
import { QuestionSolver } from "../components/QuestionSolver";
import { useName } from "../lib/lang";

export function QuestionPage() {
  const { uid = "" } = useParams();
  return <QuestionView key={uid} uid={uid} />; // fresh state for every question
}

function QuestionView({ uid }: { uid: string }) {
  const question = useQuestion(uid);
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const listQuery = params.toString() ? `?${params}` : "";

  if (question.isPending) return <p className="muted">Loading…</p>;
  if (question.isError) return <p className="error">{question.error.message}</p>;
  const q = question.data;

  return (
    <article className="question-page">
      <nav className="question-nav" aria-label="Question navigation">
        <Link className="button" to={`${q.flashcard ? "/flashcards" : "/exams"}${listQuery}`}>
          {q.flashcard ? (listQuery ? "← All cards" : "← Decks") : "← All questions"}
        </Link>
        <span className="spacer" />
        <div className="pager-buttons">
          <NavButton uid={q.previous_uid} query={listQuery} label="Previous question">
            ‹ Previous
          </NavButton>
          <NavButton uid={q.next_uid} query={listQuery} label="Next question">
            Next ›
          </NavButton>
        </div>
      </nav>
      <QuestionHeader q={q} />
      <Markdown className="stem">{q.stem}</Markdown>
      <QuestionSolver
        q={q}
        onDone={q.next_uid ? () => navigate(`/questions/${q.next_uid}${listQuery}`) : undefined}
        continueLabel="Next question"
      />
      <Explanation q={q} />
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
  return (
    <header className="question-head">
      <h1>
        {q.edition_title || `${q.exam_title} ${q.edition}`} · {q.flashcard ? "Card" : "Question"} {q.number}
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
          <span className="tag secondary" title="No subject">–</span>
        )}
        {q.secondary_subjects.map((s) => (
          <span key={s.id} className="tag secondary" title={s.id}>
            + {name(s.names)}
          </span>
        ))}
        {q.group && <span className="tag">shared context</span>}
        {q.annulled && <span className="tag warn">annulled</span>}
        {q.record?.repeat && <span className="tag">in repeat queue</span>}
        {!!q.record?.times_seen && (
          <span className="muted">
            answered {q.record.times_seen}× · last {q.record.last_correct ? "right" : "wrong"}
          </span>
        )}
      </div>
    </header>
  );
}
