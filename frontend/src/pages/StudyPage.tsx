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
import { EditableQuestion } from "../components/QuestionEditor";
import { QuestionSolver } from "../components/QuestionSolver";
import { useLocale, useName, useT } from "../lib/lang";
import { useSubjectIndex } from "../lib/taxonomy";
import { QuestionHeader } from "./QuestionPage";

export function StudyPage() {
  const { sessionId = "" } = useParams();
  const id = Number(sessionId);
  const session = useSession(id);
  const next = useSessionNext(id);
  const end = useEndSession(id);
  const skip = useSkip(id);
  const client = useQueryClient();
  const t = useT();

  if (session.isPending) return <p className="muted">{t.common.loading}</p>;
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
      <nav className="study-bar" aria-label={t.study.session}>
        <strong>{t.study.session}</strong>
        <span className="muted">{t.study.progress(s.answered, s.correct)}</span>
        <span className="spacer" />
        {uid && (
          <button onClick={() => skip.mutate(uid)} disabled={skip.isPending} title={t.study.skipTitle}>
            {t.study.skip}
          </button>
        )}
        <button className="primary" onClick={() => end.mutate()} disabled={end.isPending}>
          {t.study.end}
        </button>
      </nav>

      {next.isPending && <p className="muted">{t.study.picking}</p>}
      {next.isError && <p className="error">{next.error.message}</p>}
      {next.data && !uid && (
        <div className="card empty">
          <p>
            <strong>{t.study.done}</strong> {t.study.doneMore}
          </p>
          <button className="primary" onClick={() => end.mutate()}>
            {t.study.seeSummary}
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
  const t = useT();
  if (question.isPending) return <p className="muted">{t.common.loading}</p>;
  if (question.isError) return <p className="error">{question.error.message}</p>;
  const q = question.data;
  return (
    <>
      <QuestionHeader q={q} extra={reason && <span className="tag reason">{t.study.reasons[reason] ?? reason}</span>} />
      <EditableQuestion q={q}>
        <QuestionSolver q={q} sessionId={sessionId} onDone={onDone} continueLabel={t.question.nextQuestion} />
      </EditableQuestion>
      {/* a flashcard's explanation opens after answering, above the rating (QuestionSolver) */}
      {!q.flashcard && <Explanation q={q} />}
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
  const t = useT();
  const locale = useLocale();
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
      <h1>{t.study.summary}</h1>
      {!data && <p className="muted">{t.common.loading}</p>}
      {data && (
        <>
          <p className="big">
            {t.study.summaryLine(data.answered, data.correct)}
            {data.accuracy !== null && data.accuracy !== undefined && ` · ${Math.round(data.accuracy * 100)}%`}
          </p>
          {data.subjects.length > 0 && (
            <table className="card summary-table">
              <thead>
                <tr>
                  <th>{t.study.subject}</th>
                  <th>{t.study.right}</th>
                  <th>{t.study.nextReview}</th>
                </tr>
              </thead>
              <tbody>
                {data.subjects.map((r) => (
                  <tr key={r.subject_id}>
                    <td>{name(subjects.get(r.subject_id)?.names) || r.subject_id}</td>
                    <td>
                      {r.correct}/{r.answered}
                    </td>
                    <td>{r.due ? new Date(r.due).toLocaleDateString(locale) : "–"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </>
      )}
      <div className="actions">
        <Link className="button" to={back}>
          {flashcards ? t.study.backToDecks : t.study.backToQuestions}
        </Link>
        <button
          className="primary"
          disabled={start.isPending}
          onClick={() => start.mutate(filters, { onSuccess: (s) => navigate(`/study/${s.id}`) })}
        >
          {t.study.again}
        </button>
      </div>
    </article>
  );
}
