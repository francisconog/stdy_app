/**
 * A study session: questions served one at a time from the session's filters (repeat queue, then subjects due
 * for review, then new questions, then the ones seen longest ago), answered and rated like anywhere else;
 * ends with a summary.
 */
import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { Link, useNavigate, useParams } from "react-router";
import type { Schemas } from "../api/client";
import { keys, useEndSession, useQuestion, useSession, useSessionNext, useSkip, useStartSession } from "../api/hooks";
import { Explanation } from "../components/Explanation";
import { Markdown } from "../components/Markdown";
import { QuestionSolver } from "../components/QuestionSolver";
import { useName } from "../lib/lang";
import { useSubjectIndex } from "../lib/taxonomy";
import { QuestionHeader } from "./QuestionPage";

const REASONS: Record<string, string> = {
  learning: "Learning step",
  repeat: "From your repeat queue",
  due: "Subject due for review",
  new: "New question",
  review: "Seen before",
};

export function StudyPage() {
  const { sessionId = "" } = useParams();
  const id = Number(sessionId);
  const session = useSession(id);
  const next = useSessionNext(id);
  const end = useEndSession(id);
  const skip = useSkip(id);
  const client = useQueryClient();

  if (session.isPending) return <p className="muted">Loading…</p>;
  if (session.isError) return <p className="error">{session.error.message}</p>;
  const s = session.data;

  if (s.ended_at || end.data) return <Summary sessionId={id} summary={end.data} filters={s.filters} />;

  const uid = next.data?.uid;
  function advance() {
    client.invalidateQueries({ queryKey: keys.session(id) }); // progress counters
    client.invalidateQueries({ queryKey: keys.sessionNext(id) });
  }

  return (
    <article className="question-page study">
      <nav className="study-bar" aria-label="Study session">
        <strong>Study session</strong>
        <span className="muted">
          {s.answered} answered · {s.correct} right
          {s.answered > 0 && ` (${Math.round((100 * s.correct) / s.answered)}%)`}
        </span>
        <span className="spacer" />
        {uid && (
          <button onClick={() => skip.mutate(uid)} disabled={skip.isPending} title="Leave this question out of the session">
            Skip
          </button>
        )}
        <button className="primary" onClick={() => end.mutate()} disabled={end.isPending}>
          End session
        </button>
      </nav>

      {next.isPending && <p className="muted">Picking a question…</p>}
      {next.isError && <p className="error">{next.error.message}</p>}
      {next.data && !uid && (
        <div className="card empty">
          <p>
            <strong>That's everything for now.</strong> Nothing more to serve in this session.
          </p>
          <button className="primary" onClick={() => end.mutate()}>
            See the summary
          </button>
        </div>
      )}
      {uid && <SessionQuestion key={uid} uid={uid} sessionId={id} reason={next.data?.reason} onDone={advance} />}
    </article>
  );
}

function SessionQuestion({
  uid,
  sessionId,
  reason,
  onDone,
}: {
  uid: string;
  sessionId: number;
  reason?: string | null;
  onDone: () => void;
}) {
  const question = useQuestion(uid);
  if (question.isPending) return <p className="muted">Loading…</p>;
  if (question.isError) return <p className="error">{question.error.message}</p>;
  const q = question.data;
  return (
    <>
      <QuestionHeader q={q} extra={reason && <span className="tag reason">{REASONS[reason] ?? reason}</span>} />
      <Markdown className="stem">{q.stem}</Markdown>
      <QuestionSolver q={q} sessionId={sessionId} onDone={onDone} continueLabel="Next question" />
      <Explanation q={q} />
    </>
  );
}

function Summary({
  sessionId,
  summary,
  filters,
}: {
  sessionId: number;
  summary?: Schemas["SummaryOut"];
  filters: Record<string, unknown>;
}) {
  const end = useEndSession(sessionId); // ending again just returns the summary of an ended session
  const start = useStartSession();
  const navigate = useNavigate();
  const subjects = useSubjectIndex();
  const name = useName();
  const data = summary ?? end.data;
  const needsFetch = !summary;
  // an ended session (e.g. reopened later): ending again is a no-op that returns its summary
  useEffect(() => {
    if (needsFetch) end.mutate();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once per mount
  }, [needsFetch]);
  // back to the section the session came from: flashcards go to the deck list, exams keep their filters
  const flashcards = filters.type === "flashcard";
  const listQuery = new URLSearchParams(
    Object.entries(filters).flatMap(([k, v]) => (v && k !== "type" ? [[k, String(v)]] : [])),
  ).toString();
  const back = flashcards ? "/flashcards" : `/exams${listQuery ? `?${listQuery}` : ""}`;

  return (
    <article className="study-summary">
      <h1>Session summary</h1>
      {!data && <p className="muted">Loading…</p>}
      {data && (
        <>
          <p className="big">
            {data.answered} answered · {data.correct} right
            {data.accuracy !== null && data.accuracy !== undefined && ` · ${Math.round(data.accuracy * 100)}%`}
          </p>
          {data.subjects.length > 0 && (
            <table className="card summary-table">
              <thead>
                <tr>
                  <th>Subject</th>
                  <th>Right</th>
                  <th>Next review</th>
                </tr>
              </thead>
              <tbody>
                {data.subjects.map((r) => (
                  <tr key={r.subject_id}>
                    <td>{name(subjects.get(r.subject_id)?.names) || r.subject_id}</td>
                    <td>
                      {r.correct}/{r.answered}
                    </td>
                    <td>{r.due ? new Date(r.due).toLocaleDateString() : "–"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </>
      )}
      <div className="actions">
        <Link className="button" to={back}>
          {flashcards ? "← Back to decks" : "← Back to questions"}
        </Link>
        <button
          className="primary"
          disabled={start.isPending}
          onClick={() => start.mutate(filters, { onSuccess: (s) => navigate(`/study/${s.id}`) })}
        >
          Study again
        </button>
      </div>
    </article>
  );
}
