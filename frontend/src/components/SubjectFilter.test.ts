import { describe, expect, it } from "vitest";
import { countedTaxonomy } from "./SubjectFilter";

const names = { pt: "x" };
const taxonomy = [
  {
    id: "dir",
    names,
    courses: [
      { id: "dir.crim", names, subjects: [{ id: "dir.crim.a", names, question_count: 3 }, { id: "dir.crim.b", names, question_count: 0 }] },
      { id: "dir.lpe", names, subjects: [{ id: "dir.lpe.a", names, question_count: 0 }] },
    ],
  },
  { id: "mat", names, courses: [{ id: "mat.calc", names, subjects: [{ id: "mat.calc.a", names, question_count: 0 }] }] },
];

describe("countedTaxonomy", () => {
  it("keeps only what has items, with counts per level", () => {
    const out = countedTaxonomy(taxonomy);
    expect(out.map((f) => [f.id, f.count])).toEqual([["dir", 3]]);
    expect(out[0].courses.map((c) => [c.id, c.count, c.subjects.map((s) => s.id)])).toEqual([["dir.crim", 3, ["dir.crim.a"]]]);
  });

  it("keeps a selected subject with nothing in it, and the levels above it", () => {
    const out = countedTaxonomy(taxonomy, [undefined, undefined, "mat.calc.a"]);
    expect(out.map((f) => [f.id, f.count])).toEqual([["dir", 3], ["mat", 0]]);
    expect(out[1].courses[0].subjects.map((s) => s.id)).toEqual(["mat.calc.a"]);
  });
});
