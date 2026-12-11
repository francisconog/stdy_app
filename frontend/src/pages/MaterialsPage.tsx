/**
 * Materials (subscription level 2): `/materials` lists the materials of the teachers whose catalog the student has
 * (locked below level 2: the title, and "ask your teacher"); `/materials/:id/:chapter` reads one chapter by chapter.
 * Opening a material without a chapter goes to where the student stopped, scrolled back to the same place; the
 * position is saved as they read (a chapter and how far into it). `?version=` reads a version not applied yet:
 * its owner's preview, whose reading isn't kept. A material whose teacher added its PDF has a "Download PDF" button
 * (the copy carries the reader's name and e-mail). Who reads what is decided by the API (materials/api.py).
 */
import { BookOpen, FileDown, Lock } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, type MouseEvent } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router";
import type { Schemas } from "../api/client";
import { materialPdfUrl, useChapter, useMaterial, useMaterials, useSavePosition } from "../api/hooks";
import { Icon } from "../components/Icon";
import { Markdown } from "../components/Markdown";
import { useT } from "../lib/lang";
import { readFraction, readingMinutes, scrollFor } from "../lib/materials";
import { pct } from "../lib/stats";

type Material = Schemas["MaterialOut"];

const SAVE_AFTER_MS = 1500; // a position is saved once the reader stops scrolling for this long

export function MaterialsPage() {
  const materials = useMaterials();
  const t = useT();
  const m = t.materials;
  return (
    <div className="home materials">
      <div>
        <h1>{m.title}</h1>
        <p className="muted">{m.intro}</p>
      </div>
      {materials.isPending && <p className="muted">{t.common.loading}</p>}
      {materials.isError && <p className="error">{materials.error.message}</p>}
      {materials.data?.length === 0 && (
        <div className="card empty">
          <p>{m.none}</p>
        </div>
      )}
      {materials.data && materials.data.length > 0 && (
        <ul className="deck-list">
          {materials.data.map((x) => (
            <MaterialCard key={x.id} material={x} />
          ))}
        </ul>
      )}
    </div>
  );
}

export function MaterialCard({ material: x }: { material: Material }) {
  const m = useT().materials;
  return (
    <li className={`card deck material-card${x.locked ? " locked" : ""}`}>
      <h2>{x.title}</h2>
      <p className="muted">{m.by(x.teacher)}</p>
      <p className="deck-counts">
        {x.locked && (
          <span className="tag secondary">
            <Icon icon={Lock} />
            {m.locked}
          </span>
        )}
        {x.draft && <span className="tag status-draft">{m.draft}</span>}{" "}
        <span className="muted">
          {m.chapters(x.chapters)} · {m.readingTime(readingMinutes(x.words))}
        </span>
      </p>
      {x.progress !== null && !x.locked && (
        <>
          <div className="meter" role="meter" aria-valuemin={0} aria-valuemax={1} aria-valuenow={x.progress} aria-label={m.progress(pct(x.progress, 1))}>
            <div style={{ width: `${x.progress * 100}%` }} />
          </div>
          <p className="muted">{m.progress(pct(x.progress, 1))}</p>
        </>
      )}
      <div className="actions">
        {x.locked ? (
          <p className="muted">{m.lockedHint}</p>
        ) : (
          <>
            <Link className="button primary" to={`/materials/${x.id}`}>
              <Icon icon={BookOpen} />
              {x.position ? m.continue : m.start}
            </Link>
            {x.pdf && <PdfLink id={x.id} />}
          </>
        )}
      </div>
    </li>
  );
}

/** The material's PDF: a plain link, so the browser downloads it with the session cookie. */
function PdfLink({ id, version }: { id: number; version?: number }) {
  const m = useT().materials;
  return (
    <a className="button" href={materialPdfUrl(id, version)} download title={m.downloadPdfHint}>
      <Icon icon={FileDown} />
      {m.downloadPdf}
    </a>
  );
}

// --- the reader ----------------------------------------------------------------------------------------------
export function MaterialReaderPage() {
  const { materialId = "", chapter } = useParams();
  const [params] = useSearchParams();
  const version = params.get("version") ? Number(params.get("version")) : undefined;
  const id = Number(materialId);
  const material = useMaterial(id, version);
  const navigate = useNavigate();
  const t = useT();
  const m = t.materials;
  const suffix = version ? `?version=${version}` : "";

  // no chapter in the URL: where the reader stopped (scrolled back to the same place), else the first
  useEffect(() => {
    const data = material.data;
    if (chapter || !data || data.chapters.length === 0) return;
    const saved = data.chapters.find((c) => c.key === data.position?.chapter);
    const target = saved ?? data.chapters[0];
    navigate(`/materials/${id}/${target.key}${suffix}`, {
      replace: true,
      state: { resume: saved ? data.position?.fraction ?? 0 : 0 },
    });
  }, [chapter, material.data, id, suffix, navigate]);

  if (material.isPending) return <p className="muted">{t.common.loading}</p>;
  if (material.isError) {
    return (
      <div className="home materials">
        <Link className="button" to="/materials">
          {m.backToList}
        </Link>
        <p className="error">{material.error.message}</p>
      </div>
    );
  }
  const data = material.data;
  const index = data.chapters.findIndex((c) => c.key === chapter);
  return (
    <div className="materials reader">
      <nav className="reader-nav">
        <Link className="button" to={version ? `/teaching/materials/${id}` : "/materials"}>
          {version ? m.backToMaterial : m.backToList}
        </Link>
        {data.pdf && <PdfLink id={id} version={version} />}
      </nav>
      {data.preview && <p className="warn-note">{m.preview}</p>}
      <header className="reader-head">
        <h1>{data.title}</h1>
        <p className="muted">{m.by(data.teacher)}</p>
      </header>
      <details className="card reader-contents">
        <summary>
          <strong>{m.contents}</strong>
          {index >= 0 && <span className="muted"> · {m.chapterOf(index + 1, data.chapters.length)}</span>}
        </summary>
        <ol>
          {data.chapters.map((c) => (
            <li key={c.key}>
              <Link to={`/materials/${id}/${c.key}${suffix}`} aria-current={c.key === chapter ? "page" : undefined}>
                {c.title}
              </Link>
            </li>
          ))}
        </ol>
      </details>
      {chapter && <ChapterView materialId={id} chapterKey={chapter} version={version} preview={data.preview} />}
    </div>
  );
}

function ChapterView(props: { materialId: number; chapterKey: string; version?: number; preview: boolean }) {
  const { materialId, chapterKey, version, preview } = props;
  const chapter = useChapter(materialId, chapterKey, version);
  const save = useSavePosition(materialId);
  const location = useLocation();
  const article = useRef<HTMLElement>(null);
  const t = useT();
  const m = t.materials;
  const suffix = version ? `?version=${version}` : "";
  const resume = (location.state as { resume?: number } | null)?.resume ?? 0;

  // a new chapter opens at its top, or where the reader stopped
  useLayoutEffect(() => {
    const el = article.current;
    if (!chapter.data || !el) return;
    const go = () => {
      const box = el.getBoundingClientRect();
      window.scrollTo({ top: scrollFor(resume, box.top + window.scrollY, box.height, window.innerHeight) });
    };
    go();
    if (resume <= 0) return;
    // pictures above the spot load later and push it down: scroll again as each loads, until the reader scrolls
    const pending = [...el.querySelectorAll("img")].filter((img) => !img.complete);
    const stop = () => pending.forEach((img) => img.removeEventListener("load", go));
    pending.forEach((img) => img.addEventListener("load", go));
    const events = ["wheel", "touchstart", "keydown"] as const;
    events.forEach((e) => window.addEventListener(e, stop, { once: true }));
    return () => (stop(), events.forEach((e) => window.removeEventListener(e, stop)));
    // resume only once: going back and forth between chapters starts them at the top
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [chapter.data?.key]);

  // keep where the reader is, once they stop scrolling (and when they leave the chapter)
  const mutate = save.mutate;
  useEffect(() => {
    if (preview || !chapter.data) return;
    const key = chapter.data.key;
    let timer: number | undefined;
    let saved = -1;
    let latest = 0; // measured while the chapter is on screen: when leaving it, it's gone already
    const measure = () => {
      const box = article.current?.getBoundingClientRect();
      if (box) latest = readFraction(box.top, box.height, window.innerHeight);
    };
    const store = () => {
      if (latest === saved) return;
      saved = latest;
      mutate({ chapter: key, fraction: latest });
    };
    const onScroll = () => {
      measure();
      window.clearTimeout(timer);
      timer = window.setTimeout(store, SAVE_AFTER_MS);
    };
    measure();
    timer = window.setTimeout(() => (measure(), store()), SAVE_AFTER_MS); // opening a chapter counts as reading it
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      window.removeEventListener("scroll", onScroll);
      window.clearTimeout(timer);
      store();
    };
  }, [preview, chapter.data, mutate]);

  // a picture opens at full size (summary tables are drawn as pictures)
  function openImage(e: MouseEvent) {
    const target = e.target as HTMLElement;
    if (target instanceof HTMLImageElement) window.open(target.src, "_blank", "noopener");
  }

  if (chapter.isPending) return <p className="muted">{t.common.loading}</p>;
  if (chapter.isError) return <p className="error">{chapter.error.message}</p>;
  const c = chapter.data;
  return (
    <>
      <article className="card reader-text" ref={article}>
        <h2>{c.title}</h2>
        <div onClick={openImage}>
          <Markdown className="material-text">{c.body}</Markdown>
        </div>
      </article>
      <nav className="reader-pager">
        {c.previous ? (
          <Link className="button" to={`/materials/${materialId}/${c.previous.key}${suffix}`}>
            ‹ {m.previous}: {c.previous.title}
          </Link>
        ) : (
          <span />
        )}
        {c.next ? (
          <Link className="button primary" to={`/materials/${materialId}/${c.next.key}${suffix}`}>
            {m.next}: {c.next.title} ›
          </Link>
        ) : (
          <span className="muted">{m.finished}</span>
        )}
      </nav>
    </>
  );
}
