/**
 * The deck's owner or an admin fixes a question in place: statement, alternatives (or items), the answer key and
 * whether it was annulled, as Markdown + LaTeX with a live preview, like the explanation editor. The server marks
 * the question `locked`, so imports keep the edit (a new version of a deck uploaded by its owner replaces it).
 * Letters and item labels stay fixed here (the admin site changes the structure).
 */
import { useState, type ReactNode } from "react";
import type { Schemas } from "../api/client";
import { useQuestionContent, useSaveQuestionContent } from "../api/hooks";
import { useT } from "../lib/lang";
import { Markdown } from "./Markdown";

type Content = Schemas["ContentOut"];
type Answer = Content["answer"];
type Form = Pick<Content, "stem" | "alternatives" | "items" | "answer" | "annulled">;

/** The question's statement, with an "Edit question" button for the deck's owner and admins; `children` (the
 * solver) stays mounted but hidden while editing, so an answer already given isn't lost. */
export function EditableQuestion({ q, children }: { q: Schemas["QuestionDetail"]; children: ReactNode }) {
  const [editing, setEditing] = useState(false);
  const t = useT().editor;
  return (
    <>
      {q.can_edit && !editing && (
        <div className="question-tools">
          <button onClick={() => setEditing(true)}>{t.edit(q.flashcard)}</button>
        </div>
      )}
      {editing ? (
        <QuestionEditor q={q} onClose={() => setEditing(false)} />
      ) : (
        <Markdown className="stem">{q.stem}</Markdown>
      )}
      <div hidden={editing}>{children}</div>
    </>
  );
}

function QuestionEditor({ q, onClose }: { q: Schemas["QuestionDetail"]; onClose: () => void }) {
  const content = useQuestionContent(q.uid, true);
  const messages = useT();
  return (
    <section className="question-editor card" aria-label={messages.editor.title(q.flashcard)}>
      {content.isPending && <p className="muted">{messages.common.loading}</p>}
      {content.isError && (
        <>
          <p className="error">{content.error.message}</p>
          <button onClick={onClose}>{messages.common.cancel}</button>
        </>
      )}
      {content.data && <EditorForm q={q} content={content.data} onClose={onClose} />}
    </section>
  );
}

function EditorForm({ q, content, onClose }: { q: Schemas["QuestionDetail"]; content: Content; onClose: () => void }) {
  const initial: Form = {
    stem: content.stem,
    alternatives: content.alternatives,
    items: content.items,
    answer: content.answer,
    annulled: content.annulled,
  };
  const [form, setForm] = useState<Form>(initial);
  const save = useSaveQuestionContent(q.uid);
  const messages = useT();
  const t = messages.editor;
  const changed = JSON.stringify(form) !== JSON.stringify(initial);
  const figures = (text: string) => withFigures(text, content.figures);
  const set = (patch: Partial<Form>) => setForm((f) => ({ ...f, ...patch }));
  const kind = content.kind;
  const choice = kind === "single_choice" || kind === "multiple_select";
  const isAnswer = (letter: string) =>
    Array.isArray(form.answer) ? (form.answer as unknown[]).includes(letter) : form.answer === letter;

  function pick(letter: string) {
    if (kind === "single_choice") return set({ answer: letter });
    const current = Array.isArray(form.answer) ? (form.answer as string[]) : [];
    const next = current.includes(letter) ? current.filter((l) => l !== letter) : [...current, letter].sort();
    set({ answer: next.length ? next : null });
  }

  function itemAnswer(index: number, value: string) {
    const current =
      Array.isArray(form.answer) && form.answer.length === form.items.length
        ? [...(form.answer as boolean[])]
        : form.items.map(() => false);
    current[index] = value === "true";
    set({ answer: current });
  }

  return (
    <>
      <header>
        <strong>{t.title(q.flashcard)}</strong>
        <span className="spacer" />
        {content.locked && <span className="tag">{t.edited}</span>}
      </header>
      <p className="muted">
        {t.intro} {messages.explanation.format} <code>$…$</code> {messages.explanation.or} <code>$$…$$</code>.
        {content.figures.length > 0 && <> {t.figures}</>}
      </p>

      <label className="editor-field">
        <span>{t.statement}</span>
        <textarea value={form.stem} onChange={(e) => set({ stem: e.target.value })} rows={8} autoFocus />
      </label>

      {form.alternatives.length > 0 && (
        <fieldset className="editor-field">
          <legend>{t.alternatives}</legend>
          {choice && <span className="muted hint">{kind === "single_choice" ? t.pickCorrect : t.pickCorrectMany}</span>}
          {form.alternatives.map((a, i) => (
            <div key={a.letter} className="editor-row">
              <label className="pick" title={t.correct(a.letter)}>
                <input
                  type={kind === "multiple_select" ? "checkbox" : "radio"}
                  name="answer"
                  checked={isAnswer(a.letter)}
                  onChange={() => pick(a.letter)}
                  disabled={!choice}
                />
                <span className={`letter ${isAnswer(a.letter) ? "correct" : ""}`}>{a.letter}</span>
              </label>
              <textarea
                value={a.text}
                rows={2}
                aria-label={t.alternative(a.letter)}
                onChange={(e) =>
                  set({
                    alternatives: form.alternatives.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)),
                  })
                }
              />
            </div>
          ))}
        </fieldset>
      )}

      {form.items.length > 0 && (
        <fieldset className="editor-field">
          <legend>{t.items}</legend>
          {form.items.map((item, i) => (
            <div key={item.label} className="editor-row">
              <span className="letter">{item.label}</span>
              <textarea
                value={item.text}
                rows={2}
                aria-label={t.item(item.label)}
                onChange={(e) =>
                  set({
                    items: form.items.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)),
                  })
                }
              />
              {kind === "true_false_items" && (
                <select
                  value={Array.isArray(form.answer) ? String(form.answer[i] ?? "") : ""}
                  onChange={(e) => itemAnswer(i, e.target.value)}
                  aria-label={t.answer}
                >
                  <option value="" disabled>
                    –
                  </option>
                  <option value="true">{t.true}</option>
                  <option value="false">{t.false}</option>
                </select>
              )}
            </div>
          ))}
        </fieldset>
      )}

      {(kind === "numeric" || kind === "open") && (
        <label className="editor-field">
          <span>{t.answer}</span>
          <input
            type="text"
            value={form.answer == null ? "" : String(form.answer)}
            onChange={(e) => set({ answer: e.target.value || null })}
          />
        </label>
      )}

      <label className="editor-check">
        <input type="checkbox" checked={form.annulled} onChange={(e) => set({ annulled: e.target.checked })} />
        {t.annulled}
      </label>

      <div className="preview">
        <span className="muted">{t.preview}</span>
        <Markdown>{figures(form.stem)}</Markdown>
        {(form.alternatives.length > 0 || form.items.length > 0) && (
          <ol className="alternatives">
            {form.alternatives.map((a) => (
              <li key={a.letter} className={`alternative ${isAnswer(a.letter) ? "correct" : ""}`}>
                <span className="letter">{a.letter}</span>
                <Markdown>{figures(a.text)}</Markdown>
              </li>
            ))}
            {form.items.map((item, i) => (
              <li key={item.label} className="alternative">
                <span className="letter">{item.label}</span>
                <Markdown>{figures(item.text)}</Markdown>
                {Array.isArray(form.answer) && typeof form.answer[i] === "boolean" && (
                  <span className="tag">{form.answer[i] ? t.true : t.false}</span>
                )}
              </li>
            ))}
          </ol>
        )}
      </div>

      {save.isError && <p className="error">{save.error.message}</p>}
      <div className="explanation-actions">
        <span className="spacer" />
        <button onClick={onClose} disabled={save.isPending}>
          {messages.common.cancel}
        </button>
        <button
          className="primary"
          onClick={() => save.mutate({ ...form, answer: typedAnswer(kind, form.answer) }, { onSuccess: onClose })}
          disabled={save.isPending || !changed}
        >
          {save.isPending ? messages.common.saving : messages.common.save}
        </button>
      </div>
    </>
  );
}

/** Point the figure paths written in the markdown at their files, as the question page does. */
export function withFigures(text: string, figures: Content["figures"]): string {
  return figures.reduce((out, f) => out.split(`](${f.ref})`).join(`](${f.url})`), text);
}

/** On saving: a numeric answer typed as text is stored as a number when it reads as one; blank text is none. */
export function typedAnswer(kind: string, answer: Answer): Answer {
  if (typeof answer !== "string" || (kind !== "numeric" && kind !== "open")) return answer;
  if (!answer.trim()) return null;
  return kind === "numeric" && Number.isFinite(Number(answer)) ? Number(answer) : answer;
}
