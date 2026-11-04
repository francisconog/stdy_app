/**
 * A question's explanation, only loaded when the user asks to see it (before or after answering). Shows the
 * user's own explanation when they wrote one (the default stays one click away), otherwise the default one
 * written by the question's owner. Both are edited here: Markdown + LaTeX with a live preview.
 */
import { useState } from "react";
import type { Schemas } from "../api/client";
import { useExplanation, useSaveExplanation } from "../api/hooks";
import { Markdown } from "./Markdown";

type Which = "mine" | "default";

export function Explanation({ q }: { q: Schemas["QuestionDetail"] }) {
  const [open, setOpen] = useState(false);
  const [showDefault, setShowDefault] = useState(false);
  const [editing, setEditing] = useState<Which | null>(null);
  const explanation = useExplanation(q.uid, open);

  if (!open)
    return (
      <section className="explanation">
        <button onClick={() => setOpen(true)}>
          {q.has_explanation || q.has_my_explanation ? "Show explanation" : "Explanation"}
        </button>
      </section>
    );

  const e = explanation.data;
  const viewing: Which | null = e?.mine && !showDefault ? "mine" : e?.default ? "default" : null;

  return (
    <section className="explanation card" aria-label="Explanation">
      <header>
        <strong>{viewing === "mine" ? "Your explanation" : "Explanation"}</strong>
        <span className="spacer" />
        <button className="link" onClick={() => (setOpen(false), setEditing(null))}>
          Hide
        </button>
      </header>
      {explanation.isPending && <p className="muted">Loading…</p>}
      {explanation.isError && <p className="error">{explanation.error.message}</p>}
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
          {!viewing && <p className="muted">No explanation yet.</p>}
          <div className="explanation-actions">
            {e.mine && e.default && (
              <button className="link" onClick={() => setShowDefault(!showDefault)}>
                {showDefault ? "Show yours" : "Show the default"}
              </button>
            )}
            <span className="spacer" />
            <button onClick={() => setEditing("mine")} title="Only you see your own explanation">
              {e.mine ? "Edit yours" : "Write your own"}
            </button>
            {e.can_edit_default && (
              <button onClick={() => setEditing("default")} title="Shown to everyone without their own">
                {e.default ? "Edit default" : "Write default"}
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

  return (
    <div className="explanation-editor">
      <p className="muted">
        {which === "mine"
          ? "Your own explanation: only you see it, instead of the default."
          : "The default explanation, shown to everyone who hasn't written their own."}{" "}
        Markdown, with LaTeX between <code>$…$</code> or <code>$$…$$</code>.
      </p>
      <textarea value={text} onChange={(ev) => setText(ev.target.value)} rows={8} autoFocus aria-label="Explanation text" />
      {text.trim() && (
        <div className="preview">
          <span className="muted">Preview</span>
          <Markdown>{text}</Markdown>
        </div>
      )}
      {save.isError && <p className="error">{save.error.message}</p>}
      <div className="explanation-actions">
        {which === "mine" && initial && (
          <button onClick={() => submit("")} disabled={save.isPending}>
            Remove yours
          </button>
        )}
        <span className="spacer" />
        <button onClick={onClose} disabled={save.isPending}>
          Cancel
        </button>
        <button className="primary" onClick={() => submit(text)} disabled={save.isPending || text === initial}>
          {save.isPending ? "Saving…" : "Save"}
        </button>
      </div>
    </div>
  );
}
