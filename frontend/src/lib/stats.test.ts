import { describe, expect, it } from "vitest";
import { formatCep, formatPhone } from "./cep";
import { calendarWeeks, delta, level, pct } from "./stats";

describe("calendarWeeks", () => {
  it("lays days out in Sunday-first weeks, with blanks outside the range", () => {
    // 2026-11-04 is a Wednesday, 2026-11-10 a Tuesday
    const weeks = calendarWeeks("2026-11-04", "2026-11-10", [{ date: "2026-11-05", answers: 4, correct: 3 }]);
    expect(weeks).toHaveLength(2);
    expect(weeks[0].slice(0, 3)).toEqual([null, null, null]);
    expect(weeks[0][3]?.date).toBe("2026-11-04");
    expect(weeks[0][4]).toEqual({ date: "2026-11-05", answers: 4, correct: 3, level: 4 });
    expect(weeks[1][2]?.date).toBe("2026-11-10");
    expect(weeks[1].slice(3)).toEqual([null, null, null, null]);
  });
});

describe("numbers", () => {
  it("levels, percentages and deltas", () => {
    expect([0, 1, 5, 10].map((n) => level(n, 10))).toEqual([0, 1, 2, 4]);
    expect(pct(7, 9)).toBe("78%");
    expect(pct(0, 0)).toBe("–");
    expect([delta(5, 2), delta(2, 5), delta(3, 3)]).toEqual(["+3", "−3", "±0"]);
  });
});

describe("address formats", () => {
  it("formats CEP and phone numbers", () => {
    expect(formatCep("60020181")).toBe("60020-181");
    expect(formatCep("600")).toBe("600");
    expect(formatPhone("85999990000")).toBe("(85) 99999-0000");
    expect(formatPhone("8532220000")).toBe("(85) 3222-0000");
  });
});
