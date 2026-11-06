/** Helpers for the home page: the activity calendar's grid and number formats. */

export type Day = { date: string; answers: number; correct: number };
export type Cell = Day & { level: 0 | 1 | 2 | 3 | 4 };

const DAY_MS = 86_400_000;

/** "2026-11-05" -> ms at UTC midnight (calendar days, free of the browser's time zone). */
function utc(iso: string): number {
  const [y, m, d] = iso.split("-").map(Number);
  return Date.UTC(y, m - 1, d);
}

function iso(ms: number): string {
  return new Date(ms).toISOString().slice(0, 10);
}

/** Shade 1-4 by the share of the busiest day (0 = no answers). */
export function level(answers: number, max: number): Cell["level"] {
  if (answers <= 0 || max <= 0) return 0;
  return Math.min(4, Math.ceil((answers / max) * 4)) as Cell["level"];
}

/** Weeks (columns, Sunday first) from `start` to `today`; days outside the range are null. */
export function calendarWeeks(start: string, today: string, days: Day[]): (Cell | null)[][] {
  const byDate = new Map(days.map((d) => [d.date, d]));
  const max = Math.max(0, ...days.map((d) => d.answers));
  const first = utc(start);
  const last = utc(today);
  const sunday = first - new Date(first).getUTCDay() * DAY_MS;
  const weeks: (Cell | null)[][] = [];
  for (let weekStart = sunday; weekStart <= last; weekStart += 7 * DAY_MS) {
    const week: (Cell | null)[] = [];
    for (let i = 0; i < 7; i++) {
      const ms = weekStart + i * DAY_MS;
      if (ms < first || ms > last) {
        week.push(null);
        continue;
      }
      const date = iso(ms);
      const day = byDate.get(date) ?? { date, answers: 0, correct: 0 };
      week.push({ ...day, level: level(day.answers, max) });
    }
    weeks.push(week);
  }
  return weeks;
}

/** "Nov 5" ("5 de nov.") style label of a calendar date, in the given locale (the app's language). */
export function shortDate(
  isoDate: string,
  options: Intl.DateTimeFormatOptions = { month: "short", day: "numeric" },
  locale?: string,
) {
  return new Date(utc(isoDate)).toLocaleDateString(locale, { ...options, timeZone: "UTC" });
}

/** 7 of 9 -> "78%"; nothing answered -> "–". */
export function pct(part: number, whole: number): string {
  return whole > 0 ? `${Math.round((part / whole) * 100)}%` : "–";
}

/** Signed change against a previous value: "+12", "−3", "±0". */
export function delta(now: number, before: number): string {
  const d = now - before;
  return d > 0 ? `+${d}` : d < 0 ? `−${-d}` : "±0";
}
