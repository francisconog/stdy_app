import { describe, expect, it } from "vitest";
import { formatDue, interval } from "./time";

const now = Date.parse("2026-10-06T12:00:00Z");
const after = (ms: number) => new Date(now + ms).toISOString();
const MIN = 60_000;

describe("interval", () => {
  it("shows minutes and hours below a day, then days, months, years", () => {
    expect(interval(after(10 * MIN), "en", now)).toBe("<10 min");
    expect(interval(after(20_000), "en", now)).toBe("<1 min");
    expect(interval(after(5.5 * MIN - 3_000), "en", now)).toBe("<6 min"); // Hard on a new card, seconds later
    expect(interval(after(5 * 60 * MIN), "en", now)).toBe("5 h");
    expect(interval(after(26 * 60 * MIN), "en", now)).toBe("1 d");
    expect(interval(after(3 * 1440 * MIN), "en", now)).toBe("3 d");
    expect(interval(after(90 * 1440 * MIN), "en", now)).toBe("3 mo");
    expect(interval(after(548 * 1440 * MIN), "en", now)).toBe("1.5 y");
  });

  it("speaks Portuguese", () => {
    expect(interval(after(90 * 1440 * MIN), "pt", now)).toBe("3 m");
    expect(interval(after(548 * 1440 * MIN), "pt", now)).toBe("1,5 a");
  });
});

describe("formatDue", () => {
  it("is precise for today, plain for later", () => {
    expect(formatDue(after(0), "en", now)).toBe("now");
    expect(formatDue(after(90 * MIN), "en", now)).toMatch(/^in 2 h \(/);
    expect(formatDue(after(1440 * MIN), "en", now)).toBe("tomorrow");
    expect(formatDue(after(12 * 1440 * MIN), "en", now)).toMatch(/^in 12 days/);
  });

  it("speaks Portuguese, with Brazilian dates", () => {
    expect(formatDue(after(1440 * MIN), "pt", now)).toBe("amanhã");
    expect(formatDue(after(12 * 1440 * MIN), "pt", now)).toBe("em 12 dias (18/10/2026)");
  });
});
