import { describe, expect, it } from "vitest";
import { formatDue, interval } from "./time";

const now = Date.parse("2026-10-06T12:00:00Z");
const after = (ms: number) => new Date(now + ms).toISOString();
const MIN = 60_000;

describe("interval", () => {
  it("shows minutes and hours below a day, then days, months, years", () => {
    expect(interval(after(10 * MIN), now)).toBe("10 min");
    expect(interval(after(20_000), now)).toBe("1 min");
    expect(interval(after(5 * 60 * MIN), now)).toBe("5 h");
    expect(interval(after(26 * 60 * MIN), now)).toBe("1 d");
    expect(interval(after(3 * 1440 * MIN), now)).toBe("3 d");
    expect(interval(after(90 * 1440 * MIN), now)).toBe("3 mo");
    expect(interval(after(548 * 1440 * MIN), now)).toBe("1.5 y");
  });
});

describe("formatDue", () => {
  it("is precise for today, plain for later", () => {
    expect(formatDue(after(0), now)).toBe("now");
    expect(formatDue(after(90 * MIN), now)).toMatch(/^in 2 h \(/);
    expect(formatDue(after(1440 * MIN), now)).toBe("tomorrow");
    expect(formatDue(after(12 * 1440 * MIN), now)).toMatch(/^in 12 days/);
  });
});
