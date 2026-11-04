/** Human-readable times until a due date: sub-day intervals in minutes and hours (FSRS can schedule them). */
const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

function untilMs(iso: string, now: number): number {
  return Math.max(0, new Date(iso).getTime() - now);
}

/** "10 min", "5 h", "3 d", "2 mo", "1.5 y": the short form on the rating buttons. */
export function interval(iso: string, now = Date.now()): string {
  const ms = untilMs(iso, now);
  if (ms < HOUR) return `${Math.max(1, Math.round(ms / MINUTE))} min`;
  if (ms < DAY) return `${Math.round(ms / HOUR)} h`;
  if (ms < 60 * DAY) return `${Math.round(ms / DAY)} d`;
  if (ms < 365 * DAY) return `${Math.round(ms / (30 * DAY))} mo`;
  return `${Math.round((ms / (365 * DAY)) * 10) / 10} y`;
}

/** "in 5 h (14:30)", "tomorrow", "in 12 days (10/18/2026)". */
export function formatDue(iso: string, now = Date.now()): string {
  const ms = untilMs(iso, now);
  const at = new Date(iso);
  if (ms < MINUTE) return "now";
  if (ms < DAY) return `in ${interval(iso, now)} (${at.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })})`;
  const days = Math.round(ms / DAY);
  if (days === 1) return "tomorrow";
  return `in ${days} days (${at.toLocaleDateString()})`;
}
