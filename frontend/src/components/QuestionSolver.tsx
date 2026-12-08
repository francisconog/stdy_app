/**
 * Answering a question, shared by browsing (QuestionPage) and study sessions (StudyPage):
 * pick an alternative → see the result → rate it, right or wrong: Repeat (FSRS Again; a question also goes to
 * the repeat queue) / Hard / Good / Easy, each showing the next review: of the question's subject, or of the
 * flashcard itself → continue. A flashcard's explanation opens by itself after answering, above the rating, so the
 * card is rated after reading it (exam questions keep theirs below, on request: the pages render it).
 * Keyboard: A–E choose, Enter answers; then 1/2/3/4 rate (Enter = Good if right, Repeat if wrong), as in Anki.
 * Without the connection (a study session hands over the answer key): the answer is graded here, rated without the
 * next-review previews, and waits in the outbox (lib/outbox.ts) with its rating; a rating that can't be sent
 * waits there too. Every answer carries an id, so sending it again never counts twice.
 */
import { useEffect, useRef, useState, type ReactNode } from "react";
import type { Schemas } from "../api/client";
import { useAnswer, useRate, useSetRepeat } from "../api/hooks";
import { Explanation } from "./Explanation";
import { Markdown } from "./Markdown";
import { useName, useT } from "../lib/lang";
import { isConnectionError, newId, outbox, type AnswerBody } from "../lib/outbox";
import { useTimeFormat } from "../lib/time";

type Question = Schemas["QuestionDetail"];
type Attempt = Schemas["AttemptOut"];
type Key = Schemas["AheadOut"]["answer"];

export function QuestionSolver({
  q,
  sessionId,
  answerKey,
  offline = false,
  onDone,
  continueLabel,
}: {
  q: Question;
  sessionId?: number;
  /** The answer key (study sessions): grades the answer here when the connection drops. */
  answerKey?: Key;
  /** The session already goes on without the connection: grade here at once, without waiting on a request. */
  offline?: boolean;
  /** Called when the user is finished with this question (after rating, or "Continue"). */
  onDone?: () => void;
  /** What finishing leads to, e.g. "Next question"; no continue button without onDone. */
  continueLabel?: ReactNode;
}) {
  const answer = useAnswer(q.uid);
  const rate = useRate(q.uid);
  const [choice, setChoice] = useState<string | null>(null);
  const [rated, setRated] = useState<{ card: Schemas["CardOut"] | null; rating: number } | null>(null);
  const [gradedHere, setGradedHere] = useState<Attempt | null>(null); // no connection: graded with answerKey
  const [waiting, setWaiting] = useState(false); // something of this answer waits in the outbox
  const startedAt = useRef(Date.now());
  const sent = useRef<{ body: AnswerBody; answeredAt: number } | null>(null);
  const clientId = useRef(newId());
  const result = answer.data ?? gradedHere ?? undefined;
  const letters = q.alternatives.map((a) => a.letter);
  const pendingRating = !!result && result.rating_options.length > 0 && !rated;
  const messages = useT();
  const t = messages.solver;

  function submit() {
    if (!choice || answer.isPending || result) return;
    const body = {
      response: choice,
      time_spent_ms: Date.now() - startedAt.current,
      session_id: sessionId ?? null,
      client_id: clientId.current, // the same on a retry: counted once
    };
    sent.current = { body, answeredAt: Date.now() };
    const keepHere = (key: Key) => {
      setGradedHere(gradeHere(q, body.response, key));
      outbox.add({ kind: "answer", uid: q.uid, ...sent.current! }); // sent even if it's never rated
      setWaiting(true);
    };
    if (offline && answerKey !== undefined) return keepHere(answerKey);
    answer.mutate({ ...body, answered_ms_ago: 0 }, {
      onError: (e) => {
        if (answerKey !== undefined && isConnectionError(e)) keepHere(answerKey);
      },
    });
  }

  function afterRating(rating: number, card: Schemas["CardOut"] | null) {
    setRated({ card, rating });
    if (sessionId !== undefined) onDone?.(); // in a session, rating moves on
  }

  function chooseRating(rating: number) {
    if (!result || rate.isPending) return;
    if (gradedHere) {
      // the answer still waits (or went meanwhile): the same id with the rating replaces it, or rates the one sent
      outbox.add({ kind: "answer", uid: q.uid, body: { ...sent.current!.body, rating }, answeredAt: sent.current!.answeredAt });
      return afterRating(rating, null);
    }
    rate.mutate(
      { attemptId: result.id, rating },
      {
        onSuccess: (card) => afterRating(rating, card),
        onError: (e) => {
          if (!isConnectionError(e)) return;
          outbox.add({ kind: "rating", attemptId: result.id, rating });
          setWaiting(true);
          afterRating(rating, null);
        },
      },
    );
  }

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement || e.ctrlKey || e.metaKey) return;
      if (e.target instanceof Element && e.target.closest(".explanation")) return; // its own buttons and editor
      if (document.querySelector(".question-editor")) return; // an admin is editing the question: solver hidden
      if (!result) {
        const letter = e.key.toUpperCase();
        if (letters.includes(letter)) setChoice(letter);
        else if (e.key === "Enter") submit();
      } else if (pendingRating) {
        const byKey: Record<string, number> = { "1": 1, "2": 2, "3": 3, "4": 4, Enter: defaultRating(result) };
        if (byKey[e.key] && result.rating_options.some((o) => o.rating === byKey[e.key])) chooseRating(byKey[e.key]);
      } else if (e.key === "Enter" && onDone) {
        onDone();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  function stateOf(letter: string): string {
    if (!result) return letter === choice ? "selected" : "";
    if (result.correct_answer === letter) return "correct";
    if (letter === choice) return "wrong";
    return "dim";
  }

  if (q.kind !== "single_choice") return <p className="muted">{messages.question.unsupported(q.kind)}</p>;

  return (
    <section className="answer">
      <ol className="alternatives">
        {q.alternatives.map((a) => (
          <li key={a.letter}>
            <button
              type="button"
              className={`alternative ${stateOf(a.letter)}`}
              onClick={() => !result && setChoice(a.letter)}
              aria-pressed={choice === a.letter}
              disabled={!!result}
            >
              <span className="letter">{a.letter}</span>
              <Markdown>{a.text}</Markdown>
            </button>
          </li>
        ))}
      </ol>

      {!result && (
        <div className="actions">
          <button className="primary" onClick={submit} disabled={!choice || answer.isPending}>
            {answer.isPending ? t.checking : t.answer}
          </button>
          <span className="muted hint">{t.keys}</span>
        </div>
      )}
      {answer.isError && !gradedHere && <p className="error">{answer.error.message}</p>}
      {result && (
        <Result
          q={q}
          result={result}
          gradedHere={!!gradedHere}
          waiting={waiting}
          rated={rated}
          pendingRating={pendingRating}
          onRate={chooseRating}
          rating={rate.isPending}
          rateError={rate.isError && !waiting ? rate.error.message : null}
          onDone={onDone}
          continueLabel={continueLabel}
        />
      )}
    </section>
  );
}

/** The result of an answer graded here, without the connection: every rating offered, without its next review
 * (the server's to compute), when the answer may count (gradable; a question needs a subject). Whether it counts
 * (the 24-hour rule) is the server's call when it arrives. */
function gradeHere(q: Question, choice: string, key: Key): Attempt {
  const isCorrect = typeof key === "string" ? key.toUpperCase() === choice.toUpperCase() : null;
  const counts = isCorrect !== null && (q.flashcard || !!q.subject);
  return {
    id: 0,
    is_correct: isCorrect,
    correct_answer: key,
    annulled: false,
    times_seen: 0,
    counts_for_schedule: counts,
    rating_options: counts ? [1, 2, 3, 4].map((rating) => ({ rating, name: "", due: "" })) : [],
    card: null,
    repeat: false,
  };
}

/** What Enter picks: Good after a right answer, Repeat after a wrong one. */
function defaultRating(result: Attempt): number {
  return result.is_correct ? 3 : 1;
}

function Result({
  q,
  result,
  gradedHere,
  waiting,
  rated,
  pendingRating,
  onRate,
  rating,
  rateError,
  onDone,
  continueLabel,
}: {
  q: Question;
  result: Attempt;
  gradedHere: boolean;
  waiting: boolean;
  rated: { card: Schemas["CardOut"] | null; rating: number } | null;
  pendingRating: boolean;
  onRate: (rating: number) => void;
  rating: boolean;
  rateError: string | null;
  onDone?: () => void;
  continueLabel?: ReactNode;
}) {
  const name = useName();
  const t = useT().solver;
  const time = useTimeFormat();
  const subject = q.flashcard ? t.thisCard : q.subject ? `“${name(q.subject.names)}”` : t.thisSubject;
  // flashcards have their own card: Again brings that card back in a minute, not via the repeat queue
  const hint = (r: number) => (q.flashcard && t.flashcardHints[r]) || t.ratings[r]?.hint;
  const pCorrect = (q.stats as { p_correct?: number } | null)?.p_correct;
  const card = rated?.card ?? result.card;
  const tone = result.is_correct === true ? "ok" : result.is_correct === false ? "bad" : "";

  return (
    <div className={`result ${tone}`}>
      <p className="verdict">
        <strong>
          {result.is_correct === null
            ? t.annulled
            : result.is_correct
              ? t.correct
              : t.wrong(String(result.correct_answer))}
        </strong>
        {pCorrect !== undefined && <span className="muted">{t.examinees(pCorrect)}</span>}
      </p>

      {q.flashcard && <Explanation q={q} defaultOpen={q.has_explanation || q.has_my_explanation} />}

      {pendingRating && (
        <div className="rating">
          <span className="muted">{t.howWasIt}</span>
          {result.rating_options.map((o) => (
            <button
              key={o.rating}
              className={o.rating === defaultRating(result) ? "primary" : ""}
              onClick={() => onRate(o.rating)}
              disabled={rating}
              title={o.due ? t.rateTitle(hint(o.rating) ?? "", subject, time.due(o.due), o.rating) : hint(o.rating)}
            >
              <span>{t.ratings[o.rating]?.label ?? o.name}</span>
              {o.due && <small>{time.interval(o.due)}</small>}
            </button>
          ))}
        </div>
      )}
      {rateError && <p className="error">{rateError}</p>}
      {card && (
        <p className="muted">
          {t.nextReview(subject, time.due(card.due))}
          {rated?.rating === 1 && !q.flashcard && t.inRepeatQueue}
        </p>
      )}
      {!result.counts_for_schedule && result.is_correct !== null && !gradedHere && (
        <p className="muted">{t.notCounted}</p>
      )}
      {waiting && <p className="muted">{t.waiting}</p>}

      <div className="result-actions">
        {!result.counts_for_schedule && !gradedHere && <RepeatButton uid={q.uid} initial={result.repeat} />}
        <span className="spacer" />
        {onDone && !pendingRating && (
          <button className="primary" onClick={onDone}>
            {continueLabel ?? t.continue} →
          </button>
        )}
      </div>
    </div>
  );
}

/** For answers that don't count for the schedule: queue the question without rating it. */
function RepeatButton({ uid, initial }: { uid: string; initial: boolean }) {
  const setRepeat = useSetRepeat(uid);
  const [on, setOn] = useState(initial);
  const t = useT().solver;
  return (
    <button
      onClick={() => setRepeat.mutate(!on, { onSuccess: (r) => setOn(r.repeat) })}
      disabled={setRepeat.isPending}
      aria-pressed={on}
      title={t.repeatTitle}
    >
      {on ? t.repeatOn : t.repeat}
    </button>
  );
}
