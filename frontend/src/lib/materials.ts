/** Reading materials: how far into a chapter the reader is, where to scroll back to, what Home offers to continue. */
import type { Schemas } from "../api/client";

type Material = Schemas["MaterialOut"];

const clamp01 = (x: number) => Math.min(1, Math.max(0, x));

/** How much of the chapter has been read: the part above the bottom of the window (0 at its start, 1 once its end
 * is in view). `top` and `height` are the chapter's box on screen, `viewport` the window's height. */
export function readFraction(top: number, height: number, viewport: number): number {
  if (height <= 0) return 1;
  return Math.round(clamp01((viewport - top) / height) * 1000) / 1000;
}

/** Where to scroll so that `fraction` of the chapter is read again: the inverse of `readFraction`. `start` is the
 * chapter's top in the page (scroll position included). */
export function scrollFor(fraction: number, start: number, height: number, viewport: number): number {
  if (fraction <= 0) return 0;
  return Math.max(0, start + clamp01(fraction) * height - viewport);
}

/** The material to continue on Home: the last one read that can still be read; else the first readable one,
 * to start. Null when there is none. (The API lists the last read first.) */
export function nextRead(materials: Material[]): Material | null {
  const readable = materials.filter((m) => !m.locked && m.chapters > 0);
  return readable.find((m) => m.position && (m.progress ?? 0) < 0.999) ?? readable.find((m) => !m.position) ?? null;
}

/** Minutes of reading, at 200 words a minute (at least one). */
export function readingMinutes(words: number): number {
  return Math.max(1, Math.round(words / 200));
}
