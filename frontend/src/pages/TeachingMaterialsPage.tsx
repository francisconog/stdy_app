/**
 * The teacher's materials, in the teacher's area: `/teaching/materials` lists them and uploads a new one (a Word
 * document, a draft until published); `/teaching/materials/:id` renames or publishes one, uploads a new version
 * (a preview of which chapters it changes, readable before it's applied) and keeps its history, each version's
 * .docx downloadable. A version can carry the PDF exported from its document (with it, or added later), which
 * students download with their name on every page. Admins see every teacher's materials. The API decides
 * (materials/api.py).
 */
import { useState, type FormEvent } from "react";
import { Link, useParams } from "react-router";
import type { Schemas } from "../api/client";
import {
  materialDocumentUrl,
  materialVersionPdfUrl,
  useApplyMaterialVersion,
  useCancelMaterialVersion,
  useMaterialVersions,
  useTeachingMaterials,
  useUpdateMaterial,
  useUploadMaterial,
  useUploadMaterialPdf,
  useUploadMaterialVersion,
} from "../api/hooks";
import { useLocale, useNumberFormat, useT } from "../lib/lang";
import { Section } from "./HomePage";

type TeachingMaterial = Schemas["TeachingMaterialOut"];
type MaterialVersion = Schemas["MaterialVersionOut"];

const CHANGED = ["changed", "new", "removed"] as const;

export function TeachingMaterialsPage() {
  const materials = useTeachingMaterials();
  const t = useT();
  const m = t.teachingMaterials;
  return (
    <div className="home teaching">
      <nav>
        <Link className="button" to="/teaching">
          {t.teaching.myDecks}
        </Link>
      </nav>
      <div>
        <h1>{m.title}</h1>
        <p className="muted">{m.intro}</p>
      </div>
      {materials.isPending && <p className="muted">{t.common.loading}</p>}
      {materials.isError && <p className="error">{materials.error.message}</p>}
      {materials.data && (
        <>
          {materials.data.length === 0 && (
            <div className="card empty">
              <p>{m.none}</p>
            </div>
          )}
          <ul className="deck-list">
            {materials.data.map((x) => (
              <li key={x.id} className="card deck">
                <h2>{x.title}</h2>
                <p className="deck-counts">
                  <span className={`tag status-${x.status}`} title={m.statusHints[x.status]}>
                    {m.statuses[x.status] ?? x.status}
                  </span>{" "}
                  <span className="muted">{m.counts(x.chapters, x.readers)}</span>
                </p>
                {x.owner && materials.data.some((y) => y.owner !== x.owner) && (
                  <p className="muted">{t.teaching.owner(x.owner)}</p>
                )}
                {!x.students_can_see && <p className="warn-note">{m.hidden}</p>}
                <div className="actions">
                  <Link className="button primary" to={`/teaching/materials/${x.id}`}>
                    {m.manage}
                  </Link>
                  <Link className="button" to={`/materials/${x.id}`}>
                    {m.read}
                  </Link>
                </div>
              </li>
            ))}
          </ul>
          <Section title={m.uploadNew}>
            <p className="muted">{m.uploadHint}</p>
            <UploadForm />
          </Section>
        </>
      )}
    </div>
  );
}

function DocumentFields(props: {
  onFile: (f: File | null) => void;
  onPdf: (f: File | null) => void;
  rights: boolean;
  onRights: (r: boolean) => void;
}) {
  const t = useT();
  return (
    <>
      <label className="field">
        <span>{t.teachingMaterials.file}</span>
        <input
          type="file"
          accept=".docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
          required
          onChange={(e) => props.onFile(e.target.files?.[0] ?? null)}
        />
      </label>
      <PdfField onPdf={props.onPdf} label={t.teachingMaterials.pdfFile} hint={t.teachingMaterials.pdfFileHint} />
      <label className="editor-check">
        <input type="checkbox" checked={props.rights} onChange={(e) => props.onRights(e.target.checked)} required />
        {t.teaching.rights}
      </label>
    </>
  );
}

function PdfField(props: { onPdf: (f: File | null) => void; label: string; hint: string; required?: boolean }) {
  return (
    <label className="field">
      <span>{props.label}</span>
      <input
        type="file"
        accept=".pdf,application/pdf"
        required={props.required}
        onChange={(e) => props.onPdf(e.target.files?.[0] ?? null)}
      />
      <small className="muted">{props.hint}</small>
    </label>
  );
}

function LeftOut({ warnings }: { warnings: string[] }) {
  const m = useT().teachingMaterials;
  if (warnings.length === 0) return null;
  return (
    <details>
      <summary>{m.leftOut}</summary>
      <ul>
        {warnings.map((w) => (
          <li key={w}>{w}</li>
        ))}
      </ul>
    </details>
  );
}

/** A new material, created as a draft. */
function UploadForm() {
  const upload = useUploadMaterial();
  const [file, setFile] = useState<File | null>(null);
  const [pdf, setPdf] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [rights, setRights] = useState(false);
  const [formKey, setFormKey] = useState(0); // a fresh file input after each upload
  const t = useT();
  const m = t.teachingMaterials;

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    upload.mutate(
      { file, pdf: pdf ?? undefined, title: title.trim() || undefined, rights },
      { onSuccess: () => (setFile(null), setPdf(null), setTitle(""), setRights(false), setFormKey((k) => k + 1)) },
    );
  }

  const result = upload.data;
  return (
    <form className="teaching-form" onSubmit={submit} key={formKey}>
      <label className="field">
        <span>{m.materialTitle}</span>
        <input type="text" value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
      </label>
      <DocumentFields onFile={setFile} onPdf={setPdf} rights={rights} onRights={setRights} />
      <div>
        <button className="primary" type="submit" disabled={!file || !rights || upload.isPending}>
          {upload.isPending ? t.teaching.uploading : t.teaching.upload}
        </button>
      </div>
      {upload.isError && <p className="error">{upload.error.message}</p>}
      {result && !upload.isPending && (
        <div className="upload-result" role="status">
          <p>
            {m.created(result.chapters)} <Link to={`/materials/${result.material.id}`}>{m.read} ›</Link>
          </p>
          <LeftOut warnings={result.warnings} />
        </div>
      )}
    </form>
  );
}

// --- one material --------------------------------------------------------------------------------------------
export function TeachingMaterialPage() {
  const { materialId = "" } = useParams();
  const materials = useTeachingMaterials();
  const t = useT();
  if (materials.isPending) return <p className="muted">{t.common.loading}</p>;
  if (materials.isError) return <p className="error">{materials.error.message}</p>;
  const material = materials.data.find((x) => x.id === Number(materialId));
  if (!material) return <p className="error">{t.materials.notFound}</p>;
  return (
    <div className="home teaching">
      <nav>
        <Link className="button" to="/teaching/materials">
          {t.teachingMaterials.myMaterials}
        </Link>
      </nav>
      <h1>{material.title}</h1>
      <Settings key={material.id} material={material} />
      <Versions material={material} />
    </div>
  );
}

function Settings({ material }: { material: TeachingMaterial }) {
  const update = useUpdateMaterial(material.id);
  const [title, setTitle] = useState(material.title);
  const t = useT();
  const m = t.teachingMaterials;
  return (
    <Section title={m.material}>
      {!material.students_can_see && <p className="warn-note">{m.hidden}</p>}
      <form
        className="teaching-form row"
        onSubmit={(e) => (e.preventDefault(), title.trim() && update.mutate({ title: title.trim() }))}
      >
        <label className="field grow">
          <span>{t.teaching.name}</span>
          <input type="text" value={title} maxLength={200} required onChange={(e) => setTitle(e.target.value)} />
        </label>
        <button type="submit" disabled={update.isPending || !title.trim() || title.trim() === material.title}>
          {t.common.save}
        </button>
      </form>
      <p>
        <span className={`tag status-${material.status}`}>{m.statuses[material.status]}</span>{" "}
        <span className="muted">
          · {m.statusHints[material.status]} · {m.counts(material.chapters, material.readers)}
        </span>
      </p>
      <div className="actions">
        <Link className="button" to={`/materials/${material.id}`}>
          {m.read}
        </Link>
        {material.status === "draft" && (
          <button
            className="primary"
            type="button"
            disabled={update.isPending}
            onClick={() => update.mutate({ status: "published" })}
          >
            {update.isPending && update.variables?.status ? m.publishing : m.publish}
          </button>
        )}
      </div>
      {material.status === "draft" && <p className="muted">{m.publishHint}</p>}
      {update.isError && <p className="error">{update.error.message}</p>}
    </Section>
  );
}

/** "Changed: 1 · New: 2": the kinds of change a version has. */
function ChangeText({ counts, withUnchanged }: { counts: MaterialVersion["counts"]; withUnchanged: boolean }) {
  const m = useT().teachingMaterials;
  const nf = useNumberFormat();
  const kinds = (withUnchanged ? (["unchanged", ...CHANGED] as const) : CHANGED).filter((k) => (counts[k] ?? 0) > 0);
  if (kinds.length === 0) return <>{m.sameVersion}</>;
  return <>{kinds.map((k) => `${m.changes[k]}: ${nf.format(counts[k] ?? 0)}`).join(" · ")}</>;
}

function Versions({ material }: { material: TeachingMaterial }) {
  const versions = useMaterialVersions(material.id);
  const apply = useApplyMaterialVersion(material.id);
  const [done, setDone] = useState<MaterialVersion | null>(null);
  const t = useT();
  const m = t.teachingMaterials;
  const locale = useLocale();
  const when = (iso: string) => new Date(iso).toLocaleString(locale, { dateStyle: "short", timeStyle: "short" });
  const pending = versions.data?.find((v) => v.status === "pending");
  const applied = versions.data?.filter((v) => v.status === "applied") ?? [];
  const current = applied.find((v) => v.number === material.version);

  return (
    <Section title={t.teaching.versions}>
      {current && (
        <>
          <h3>{m.pdfTitle}</h3>
          <p className={current.has_pdf ? "muted" : "warn-note"}>
            {current.has_pdf ? m.pdfCurrent(current.number ?? 0, current.pdf_pages) : m.pdfNone(current.number ?? 0)}
          </p>
          <PdfForm key={current.id} material={material} version={current} />
        </>
      )}
      <h3>{m.uploadVersion}</h3>
      <p className="muted">{m.versionHint}</p>
      {pending ? (
        <Preview material={material} version={pending} apply={apply} onApplied={setDone} />
      ) : (
        <VersionForm material={material} />
      )}
      {done && !pending && (
        <div className="upload-result" role="status">
          <p>{m.appliedVersion(done.number ?? 0)}</p>
        </div>
      )}
      {versions.isPending && <p className="muted">{t.common.loading}</p>}
      {versions.isError && <p className="error">{versions.error.message}</p>}
      {applied.length > 0 && (
        <div className="table-scroll">
          <table className="summary-table">
            <thead>
              <tr>
                <th>{t.teaching.version}</th>
                <th>{t.teaching.when}</th>
                <th>{t.teaching.by}</th>
                <th>{m.chapters}</th>
                <th>{t.teaching.changesColumn}</th>
                <th>{m.pdfColumn}</th>
                <th aria-label={m.download} />
              </tr>
            </thead>
            <tbody>
              {applied.map((v) => (
                <tr key={v.id}>
                  <td>v{v.number}</td>
                  <td>{when(v.applied_at ?? v.uploaded_at)}</td>
                  <td>{v.uploaded_by ?? t.common.none}</td>
                  <td>{v.chapters}</td>
                  <td>{v.number === 1 ? t.common.none : <ChangeText counts={v.counts} withUnchanged={false} />}</td>
                  <td>
                    {v.has_pdf ? (
                      <a href={materialVersionPdfUrl(material.id, v.id)} download>
                        {m.pdfColumn}
                      </a>
                    ) : (
                      <span className="muted">{t.common.none}</span>
                    )}
                  </td>
                  <td>
                    {v.has_document ? (
                      <a href={materialDocumentUrl(material.id, v.id)} download>
                        {m.download}
                      </a>
                    ) : (
                      <span className="muted">{t.teaching.notKept}</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Section>
  );
}

/** Upload a new version: a preview, nothing changes for students until it's applied. */
function VersionForm({ material }: { material: TeachingMaterial }) {
  const upload = useUploadMaterialVersion(material.id);
  const [file, setFile] = useState<File | null>(null);
  const [pdf, setPdf] = useState<File | null>(null);
  const [rights, setRights] = useState(false);
  const [formKey, setFormKey] = useState(0);
  const m = useT().teachingMaterials;

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    upload.mutate(
      { file, pdf: pdf ?? undefined, rights },
      { onSuccess: () => (setFile(null), setPdf(null), setRights(false), setFormKey((k) => k + 1)) },
    );
  }

  return (
    <form className="teaching-form" onSubmit={submit} key={formKey}>
      <DocumentFields onFile={setFile} onPdf={setPdf} rights={rights} onRights={setRights} />
      <div>
        <button className="primary" type="submit" disabled={!file || !rights || upload.isPending}>
          {upload.isPending ? m.checking : m.check}
        </button>
      </div>
      {upload.isError && <p className="error">{upload.error.message}</p>}
    </form>
  );
}

function Preview(props: {
  material: TeachingMaterial;
  version: MaterialVersion;
  apply: ReturnType<typeof useApplyMaterialVersion>;
  onApplied: (v: MaterialVersion) => void;
}) {
  const { material, version, apply, onApplied } = props;
  const cancel = useCancelMaterialVersion(material.id);
  const t = useT();
  const m = t.teachingMaterials;
  const busy = apply.isPending || cancel.isPending;
  const kinds = CHANGED.filter((k) => (version.changed[k] ?? []).length > 0);

  return (
    <div className="version-preview" role="region" aria-label={m.previewTitle}>
      <p>
        <strong>{m.previewTitle}</strong>
      </p>
      <p className="muted">{m.previewNote}</p>
      <p>
        <ChangeText counts={version.counts} withUnchanged />
      </p>
      {kinds.map((k) => (
        <details key={k}>
          <summary>
            <strong>
              {m.changes[k]}: {version.changed[k]?.length}
            </strong>
            {k === "removed" && <span className="muted"> · {m.removedHint}</span>}
          </summary>
          <ul className="version-cards">
            {(version.changed[k] ?? []).map((title) => (
              <li key={title}>{title}</li>
            ))}
          </ul>
        </details>
      ))}
      <LeftOut warnings={version.warnings} />
      <p className={version.has_pdf ? "muted" : "warn-note"}>
        {version.has_pdf ? m.previewPdf(version.pdf_pages) : m.previewNoPdf}
      </p>
      {!version.has_pdf && <PdfForm key={version.id} material={material} version={version} />}
      <div className="actions">
        <Link className="button" to={`/materials/${material.id}?version=${version.id}`}>
          {m.readPreview}
        </Link>
        <button
          className="primary"
          type="button"
          disabled={busy}
          onClick={() => apply.mutate(version.id, { onSuccess: onApplied })}
        >
          {apply.isPending ? t.teaching.applying : t.teaching.apply}
        </button>
        <button type="button" disabled={busy} onClick={() => cancel.mutate(version.id)}>
          {t.common.cancel}
        </button>
      </div>
      {apply.isError && <p className="error">{apply.error.message}</p>}
      {cancel.isError && <p className="error">{cancel.error.message}</p>}
    </div>
  );
}

/** Give a version its PDF, or replace the one it has. */
function PdfForm({ material, version }: { material: TeachingMaterial; version: MaterialVersion }) {
  const upload = useUploadMaterialPdf(material.id);
  const [file, setFile] = useState<File | null>(null);
  const [rights, setRights] = useState(false);
  const [formKey, setFormKey] = useState(0);
  const t = useT();
  const m = t.teachingMaterials;

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    upload.mutate(
      { version: version.id, file, rights },
      { onSuccess: () => (setFile(null), setRights(false), setFormKey((k) => k + 1)) },
    );
  }

  return (
    <form className="teaching-form" onSubmit={submit} key={formKey}>
      <PdfField onPdf={setFile} label={m.pdfFileFor} hint={m.pdfHowTo} required />
      <label className="editor-check">
        <input type="checkbox" checked={rights} onChange={(e) => setRights(e.target.checked)} required />
        {t.teaching.rights}
      </label>
      <div>
        <button type="submit" disabled={!file || !rights || upload.isPending}>
          {upload.isPending ? m.uploadingPdf : version.has_pdf ? m.replacePdf : m.addPdf}
        </button>
      </div>
      {upload.isError && <p className="error">{upload.error.message}</p>}
      {upload.isSuccess && !upload.isPending && (
        <p className="upload-result" role="status">
          {m.pdfSaved}
        </p>
      )}
    </form>
  );
}
