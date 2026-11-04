/**
 * Answering a question, shared by browsing (QuestionPage) and study sessions (StudyPage):
 * pick an alternative → see the result → rate it, right or wrong: Repeat soon (FSRS Again; a question also goes to
 * the repeat queue) / Hard / Good / Easy, each showing the next review: of the question's subject, or of the
 * flashcard itself → continue.
 * Keyboard: A–E choose, Enter answers; then 1/2/3/4 rate (Enter = Good if right, Repeat soon if wrong), as in Anki.
 */
import { useEffect, useRef, useState, type ReactNode } from "react";
import type { Schemas } from "../api/client";
import { useAnswer, useRate, useSetRepeat } from "../api/hooks";
import { Markdown } from "./Markdown";
import { useName } from "../lib/lang";
import { formatDue, interval } from "../lib/time";

type Question = Schemas["QuestionDetail"];
type Attempt = Schemas["AttemptOut"];

export function QuestionSolver({
  q,
  sessionId,
  onDone,
  continueLabel,
}: {
  q: Question;
  sessionId?: number;
  /** Called when the user is finished with this question (after rating, or "Continue"). */
  onDone?: () => void;
  /** What finishing leads to, e.g. "Next question"; no continue button without onDone. */
  continueLabel?: ReactNode;
}) {
  const answer = useAnswer(q.uid);
  const rate = useRate(q.uid);
  const [choice, setChoice] = useState<string | null>(null);
  const [rated, setRated] = useState<{ card: Schemas["CardOut"]; rating: number } | null>(null);
  const startedAt = useRef(Date.now());
  const result = answer.data;
  const letters = q.alternatives.map((a) => a.letter);
  const pendingRating = !!result && result.rating_options.length > 0 && !rated;

  function submit() {
    if (!choice || answer.isPending || result) return;
    answer.mutate({ response: choice, time_spent_ms: Date.now() - startedAt.current, session_id: sessionId ?? null });
  }

  function chooseRating(rating: number) {
    if (!result || rate.isPending) return;
    rate.mutate(
      { attemptId: result.id, rating },
      {
        onSuccess: (card) => {
          setRated({ card, rating });
          if (sessionId !== undefined) onDone?.(); // in a session, rating moves on
        },
      },
    );
  }

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement || e.ctrlKey || e.metaKey) return;
      if (e.target instanceof Element && e.target.closest(".explanation")) return; // its own buttons and editor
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

  if (q.kind !== "single_choice") return <p className="muted">Answering “{q.kind}” questions isn't supported yet.</p>;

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
            {answer.isPending ? "Checking…" : "Answer"}
          </button>
          <span className="muted hint">A–E to choose · Enter to answer</span>
        </div>
      )}
      {answer.isError && <p className="error">{answer.error.message}</p>}
      {result && (
        <Result
          q={q}
          result={result}
          rated={rated}
          pendingRating={pendingRating}
          onRate={chooseRating}
          rating={rate.isPending}
          rateError={rate.isError ? rate.error.message : null}
          onDone={onDone}
          continueLabel={continueLabel}
        />
      )}
    </section>
  );
}

const RATING_LABELS: Record<number, { label: string; hint: string }> = {
  1: { label: "Repeat soon", hint: "Didn't know it: this question comes back after a few others, and the subject sooner" },
  2: { label: "Hard", hint: "Got there, with effort or a guess" },
  3: { label: "Good", hint: "Knew it" },
  4: { label: "Easy", hint: "Knew it right away" },
};

/** Flashcards have their own card: Again brings that card back in a minute, not via the repeat queue. */
const FLASHCARD_HINTS: Record<number, string> = {
  1: "Didn't know it: this card comes back in a minute",
  2: "Got there, with effort",
};

/** What Enter picks: Good after a right answer, Repeat soon after a wrong one. */
function defaultRating(result: Attempt): number {
  return result.is_correct ? 3 : 1;
}

function Result({
  q,
  result,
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
  rated: { card: Schemas["CardOut"]; rating: number } | null;
  pendingRating: boolean;
  onRate: (rating: number) => void;
  rating: boolean;
  rateError: string | null;
  onDone?: () => void;
  continueLabel?: ReactNode;
}) {
  const name = useName();
  const subject = q.flashcard ? "this card" : q.subject ? `“${name(q.subject.names)}”` : "this subject";
  const hint = (r: number) => (q.flashcard && FLASHCARD_HINTS[r]) || RATING_LABELS[r]?.hint;
  const pCorrect = (q.stats as { p_correct?: number } | null)?.p_correct;
  const card = rated?.card ?? result.card;
  const tone = result.is_correct === true ? "ok" : result.is_correct === false ? "bad" : "";

  return (
    <div className={`result ${tone}`}>
      <p className="verdict">
        <strong>
          {result.is_correct === null
            ? "This question was annulled: your answer is recorded but not graded."
            : result.is_correct
              ? "Correct!"
              : `Not quite. The answer is ${result.correct_answer}.`}
        </strong>
        {pCorrect !== undefined && <span className="muted"> {pCorrect}% of examinees got it right.</span>}
      </p>

      {pendingRating && (
        <div className="rating">
          <span className="muted">How was it?</span>
          {result.rating_options.map((o) => (
            <button
              key={o.rating}
              className={o.rating === defaultRating(result) ? "primary" : ""}
              onClick={() => onRate(o.rating)}
              disabled={rating}
              title={`${hint(o.rating)} · next review of ${subject}: ${formatDue(o.due)} · key ${o.rating}`}
            >
              <span>{RATING_LABELS[o.rating]?.label ?? o.name}</span>
              <small>{interval(o.due)}</small>
            </button>
          ))}
        </div>
      )}
      {rateError && <p className="error">{rateError}</p>}
      {card && (
        <p className="muted">
          Next review of {subject}: {formatDue(card.due)}.
          {rated?.rating === 1 && !q.flashcard && " This question is in your repeat queue."}
        </p>
      )}
      {!result.counts_for_schedule && result.is_correct !== null && (
        <p className="muted">
          You answered this question in the last 24 hours: recorded, but the schedule stays as it is (questions you
          put in your repeat queue are the exception).
        </p>
      )}

      <div className="result-actions">
        {!result.counts_for_schedule && <RepeatButton uid={q.uid} initial={result.repeat} />}
        <span className="spacer" />
        {onDone && !pendingRating && (
          <button className="primary" onClick={onDone}>
            {continueLabel ?? "Continue"} →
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
  return (
    <button
      onClick={() => setRepeat.mutate(!on, { onSuccess: (r) => setOn(r.repeat) })}
      disabled={setRepeat.isPending}
      aria-pressed={on}
      title="Bring this question back after a few others (until you answer it right)"
    >
      {on ? "✓ In your repeat queue (undo)" : "Repeat soon"}
    </button>
  );
}
