/**
 * A question's explanation, only loaded when the user asks to see it (before or after answering), or right away
 * with `defaultOpen` (a flashcard after answering: QuestionSolver). Shows the
 * user's own explanation when they wrote one (the default stays one click away), otherwise the default one
 * written by the question's owner. Both are edited here: Markdown + LaTeX with a live preview.
 */
import { useState } from "react";
import type { Schemas } from "../api/client";
import { useExplanation, useSaveExplanation } from "../api/hooks";
import { useT } from "../lib/lang";
import { Markdown } from "./Markdown";

type Which = "mine" | "default";

export function Explanation({ q, defaultOpen = false }: { q: Schemas["QuestionDetail"]; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen);
  const [showDefault, setShowDefault] = useState(false);
  const [editing, setEditing] = useState<Which | null>(null);
  const explanation = useExplanation(q.uid, open);
  const t = useT().explanation;
  const loading = useT().common.loading;

  if (!open)
    return (
      <section className="explanation">
        <button onClick={() => setOpen(true)}>
          {q.has_explanation || q.has_my_explanation ? t.show : t.title}
        </button>
      </section>
    );

  const e = explanation.data;
  const viewing: Which | null = e?.mine && !showDefault ? "mine" : e?.default ? "default" : null;

  return (
    <section className="explanation card" aria-label={t.title}>
      <header>
        {/* no heading for the default one: it's plainly the explanation; yours is named, as it replaces it */}
        {viewing === "mine" && <strong>{t.yours}</strong>}
        <span className="spacer" />
        <button className="link" onClick={() => (setOpen(false), setEditing(null))}>
          {t.hide}
        </button>
      </header>
      {explanation.isPending && <p className="muted">{loading}</p>}
      {explanation.isError && !explanation.data && <p className="error">{explanation.error.message}</p>}
      {e && editing && (
        <Editor
          uid={q.uid}
          which={editing}
          initial={(editing === "mine" ? e.mine : e.default) ?? ""}
          onClose={() => setEditing(null)}
        />
      )}
      {e && !editing && (
        <>
          {viewing === "mine" && <Markdown>{e.mine!}</Markdown>}
          {viewing === "default" && <Markdown>{e.default}</Markdown>}
          {!viewing && <p className="muted">{t.none}</p>}
          <div className="explanation-actions">
            {e.mine && e.default && (
              <button className="link" onClick={() => setShowDefault(!showDefault)}>
                {showDefault ? t.showYours : t.showDefault}
              </button>
            )}
            <span className="spacer" />
            <button onClick={() => setEditing("mine")} title={t.onlyYou}>
              {e.mine ? t.editYours : t.writeYours}
            </button>
            {e.can_edit_default && (
              <button onClick={() => setEditing("default")} title={t.everyone}>
                {e.default ? t.editDefault : t.writeDefault}
              </button>
            )}
          </div>
        </>
      )}
    </section>
  );
}

function Editor({ uid, which, initial, onClose }: { uid: string; which: Which; initial: string; onClose: () => void }) {
  const [text, setText] = useState(initial);
  const save = useSaveExplanation(uid, which);
  const submit = (value: string) => save.mutate(value, { onSuccess: onClose });
  const messages = useT();
  const t = messages.explanation;

  return (
    <div className="explanation-editor">
      <p className="muted">
        {which === "mine" ? t.mineIntro : t.defaultIntro} {t.format} <code>$…$</code> {t.or} <code>$$…$$</code>.
      </p>
      <textarea value={text} onChange={(ev) => setText(ev.target.value)} rows={8} autoFocus aria-label={t.text} />
      {text.trim() && (
        <div className="preview">
          <span className="muted">{t.preview}</span>
          <Markdown>{text}</Markdown>
        </div>
      )}
      {save.isError && <p className="error">{save.error.message}</p>}
      <div className="explanation-actions">
        {which === "mine" && initial && (
          <button onClick={() => submit("")} disabled={save.isPending}>
            {t.removeYours}
          </button>
        )}
        <span className="spacer" />
        <button onClick={onClose} disabled={save.isPending}>
          {messages.common.cancel}
        </button>
        <button className="primary" onClick={() => submit(text)} disabled={save.isPending || text === initial}>
          {save.isPending ? messages.common.saving : messages.common.save}
        </button>
      </div>
    </div>
  );
}
