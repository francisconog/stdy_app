/** Human-readable times until a due date, in the app's language: sub-day intervals in minutes and hours (FSRS
 * can schedule them). */
import { useMemo } from "react";
import { LOCALES, messages, useLang, type Lang } from "./lang";

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

function untilMs(iso: string, now: number): number {
  return Math.max(0, new Date(iso).getTime() - now);
}

/** "<10 min", "5 h", "3 d", "2 mo", "1.5 y" (pt: "2 m", "1,5 a"): the short form on the rating buttons. Under an
 * hour it reads like Anki's learning steps: rounded up, with "<", since a session may bring the card back up to 20
 * minutes early (and the preview is a few seconds old by the time it's shown). */
export function interval(iso: string, lang: Lang, now = Date.now()): string {
  const ms = untilMs(iso, now);
  if (ms < HOUR) return `<${Math.max(1, Math.ceil(ms / MINUTE))} ${messages(lang).time.units.min}`;
  return span(ms, lang);
}

/** The time left, rounded: "10 min", "5 h", "3 d"... */
function span(ms: number, lang: Lang): string {
  const u = messages(lang).time.units;
  if (ms < HOUR) return `${Math.max(1, Math.round(ms / MINUTE))} ${u.min}`;
  if (ms < DAY) return `${Math.round(ms / HOUR)} ${u.h}`;
  if (ms < 60 * DAY) return `${Math.round(ms / DAY)} ${u.d}`;
  if (ms < 365 * DAY) return `${Math.round(ms / (30 * DAY))} ${u.mo}`;
  const years = new Intl.NumberFormat(LOCALES[lang], { maximumFractionDigits: 1 }).format(ms / (365 * DAY));
  return `${years} ${u.y}`;
}

/** "in 5 h (14:30)", "tomorrow", "in 12 days (10/18/2026)"; pt: "em 5 h (14:30)", "amanhã", "em 12 dias (18/10/2026)". */
export function formatDue(iso: string, lang: Lang, now = Date.now()): string {
  const t = messages(lang).time;
  const ms = untilMs(iso, now);
  const at = new Date(iso);
  if (ms < MINUTE) return t.now;
  if (ms < DAY)
    return t.inShort(span(ms, lang), at.toLocaleTimeString(LOCALES[lang], { hour: "2-digit", minute: "2-digit" }));
  const days = Math.round(ms / DAY);
  if (days === 1) return t.tomorrow;
  return t.inDays(days, at.toLocaleDateString(LOCALES[lang]));
}

/** `interval` and `formatDue` in the current language. */
export function useTimeFormat() {
  const { lang } = useLang();
  return useMemo(
    () => ({ interval: (iso: string) => interval(iso, lang), due: (iso: string) => formatDue(iso, lang) }),
    [lang],
  );
}
