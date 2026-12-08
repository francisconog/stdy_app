/**
 * A study session: questions served one at a time from the session's filters (repeat queue, then subjects due
 * for review, then new questions, then the ones seen longest ago), answered and rated like anywhere else;
 * ends with a summary.
 *
 * Through a lost connection: every few cards the page asks for a few more ahead (with their answer keys, and
 * keeps the questions in the cache); when the next one can't be fetched, it serves those, graded here, their
 * answers waiting in the outbox (lib/outbox.ts) until the connection returns. Nothing to switch on.
 */
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import type { Schemas } from "../api/client";
import {
  keys,
  useEndSession,
  usePrefetchQuestions,
  useQuestion,
  useSession,
  useSessionNext,
  useSkip,
  useStartSession,
} from "../api/hooks";
import { Explanation } from "../components/Explanation";
import { EditableQuestion } from "../components/QuestionEditor";
import { QuestionSolver } from "../components/QuestionSolver";
import { useLocale, useName, useT } from "../lib/lang";
import { isConnectionError, useOutboxSize } from "../lib/outbox";
import { useSubjectIndex } from "../lib/taxonomy";
import { QuestionHeader } from "./QuestionPage";

type Item = Schemas["AheadOut"];

const AHEAD = 3; // cards fetched ahead...
const AHEAD_LOW = 2; // ...again once fewer than this are left

export function StudyPage() {
  const { sessionId = "" } = useParams();
  const id = Number(sessionId);
  const session = useSession(id);
  const [ahead, setAhead] = useState<Item[]>([]); // unanswered cards fetched ahead, in the order picked
  const held = useRef(0);
  held.current = ahead.length;
  const next = useSessionNext(id, () => (held.current < AHEAD_LOW ? AHEAD : 0));
  const end = useEndSession(id);
  const skip = useSkip(id);
  const client = useQueryClient();
  const prefetch = usePrefetchQuestions();
  const waiting = useOutboxSize();
  const t = useT();

  // a fresh pick: new cards ahead replace the old ones; the one served now is no longer ahead
  useEffect(() => {
    const data = next.data;
    if (!data) return;
    if (data.ahead.length) {
      setAhead(data.ahead);
      prefetch(data.ahead.map((a) => a.uid));
    } else setAhead((held) => held.filter((a) => a.uid !== data.uid));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once per fetched pick
  }, [next.dataUpdatedAt]);

  // without the connection, the cards ahead; while a pick loads, the card already on screen stays
  const offline = next.isError && isConnectionError(next.error);
  const resolved: Item | null = offline
    ? (ahead[0] ?? null)
    : next.data?.uid
      ? { uid: next.data.uid, reason: next.data.reason ?? "", answer: next.data.answer ?? null }
      : null;
  const shown = useRef<Item | null>(null);
  if (!next.isFetching) shown.current = resolved;
  const item = shown.current;

  if (session.isPending) return <p className="muted">{t.common.loading}</p>;
  if (session.isError) return <p className="error">{session.error.message}</p>;
  const s = session.data;

  if (s.ended_at || end.data) return <Summary sessionId={id} summary={end.data} filters={s.filters} />;

  function advance(uid: string) {
    const left = ahead.filter((a) => a.uid !== uid);
    held.current = left.length; // read by the pick about to be fetched, before the next render
    setAhead(left);
    client.invalidateQueries({ queryKey: keys.session(id), exact: true }); // progress counters
    client.invalidateQueries({ queryKey: keys.sessionNext(id) });
  }

  return (
    <article className="question-page study">
      <nav className="study-bar" aria-label={t.study.session}>
        <strong>{t.study.session}</strong>
        <span className="muted">{t.study.progress(s.answered, s.correct)}</span>
        {waiting > 0 && <span className="tag">{t.study.waiting(waiting)}</span>}
        <span className="spacer" />
        {item && !offline && (
          <button onClick={() => skip.mutate(item.uid)} disabled={skip.isPending} title={t.study.skipTitle}>
            {t.study.skip}
          </button>
        )}
        <button className="primary" onClick={() => end.mutate()} disabled={end.isPending}>
          {t.study.end}
        </button>
      </nav>
      {end.isError && <p className="error">{end.error.message}</p>}

      {next.isPending && <p className="muted">{t.study.picking}</p>}
      {next.isError && !offline && <p className="error">{next.error.message}</p>}
      {offline && !next.isFetching && (
        <div className={item ? "muted" : "card empty"}>
          <p>{item ? t.study.offline : t.study.offlineDone}</p>
          {!item && <button onClick={() => next.refetch()}>{t.study.tryAgain}</button>}
        </div>
      )}
      {next.data && !next.data.uid && !offline && !next.isFetching && (
        <div className="card empty">
          <p>
            <strong>{t.study.done}</strong> {t.study.doneMore}
          </p>
          <button className="primary" onClick={() => end.mutate()}>
            {t.study.seeSummary}
          </button>
        </div>
      )}
      {item && (
        <SessionQuestion key={item.uid} item={item} sessionId={id} offline={offline} onDone={() => advance(item.uid)} />
      )}
    </article>
  );
}

function SessionQuestion({
  item,
  sessionId,
  offline,
  onDone,
}: {
  item: Item;
  sessionId: number;
  offline: boolean;
  onDone: () => void;
}) {
  const question = useQuestion(item.uid);
  const t = useT();
  const reason = item.reason;
  const q = question.data; // kept from the cache when a refresh fails without the connection
  if (!q && offline && (question.isError || question.fetchStatus === "paused"))
    return (
      <div className="card empty">
        <p>{t.study.notFetched}</p>
        <button onClick={onDone}>{t.question.nextQuestion}</button>
      </div>
    );
  if (!q && question.isError) return <p className="error">{question.error.message}</p>;
  if (!q) return <p className="muted">{t.common.loading}</p>;
  return (
    <>
      <QuestionHeader q={q} extra={reason && <span className="tag reason">{t.study.reasons[reason] ?? reason}</span>} />
      <EditableQuestion q={q}>
        <QuestionSolver
          q={q}
          sessionId={sessionId}
          answerKey={item.answer}
          offline={offline}
          onDone={onDone}
          continueLabel={t.question.nextQuestion}
        />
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
