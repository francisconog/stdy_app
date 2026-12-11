import { describe, expect, it } from "vitest";
import type { Schemas } from "../api/client";
import { nextRead, readFraction, readingMinutes, scrollFor } from "./materials";

const material = (over: Partial<Schemas["MaterialOut"]>): Schemas["MaterialOut"] => ({
  id: 1,
  title: "Revisão",
  teacher: "Amanda",
  chapters: 3,
  words: 900,
  locked: false,
  draft: false,
  pdf: false,
  position: null,
  progress: null,
  read_at: null,
  updated_at: null,
  ...over,
});

describe("reading position", () => {
  it("is the part of the chapter above the bottom of the window", () => {
    expect(readFraction(800, 2000, 800)).toBe(0); // the chapter starts below the window
    expect(readFraction(-200, 2000, 800)).toBe(0.5);
    expect(readFraction(-1500, 2000, 800)).toBe(1); // its end is in view
    expect(readFraction(100, 300, 800)).toBe(1); // a short chapter is read as soon as it shows
  });

  it("scrolls back to where it was", () => {
    const [start, height, viewport] = [100, 2000, 800];
    const y = scrollFor(0.5, start, height, viewport);
    expect(readFraction(start - y, height, viewport)).toBe(0.5);
    expect(scrollFor(0, start, height, viewport)).toBe(0);
    expect(scrollFor(0.1, start, height, viewport)).toBe(0); // already in view from the top
  });
});

describe("Home's next read", () => {
  it("continues the last one read, else starts one; never a locked one", () => {
    const reading = material({ id: 2, position: { chapter: "a", fraction: 0.3 }, progress: 0.1 });
    const done = material({ id: 3, position: { chapter: "c", fraction: 1 }, progress: 1 });
    const fresh = material({ id: 4 });
    const locked = material({ id: 5, locked: true });
    expect(nextRead([done, reading, fresh])?.id).toBe(2);
    expect(nextRead([done, locked, fresh])?.id).toBe(4);
    expect(nextRead([locked, done])).toBeNull();
  });

  it("counts minutes at 200 words a minute", () => {
    expect(readingMinutes(25_000)).toBe(125);
    expect(readingMinutes(10)).toBe(1);
  });
});
