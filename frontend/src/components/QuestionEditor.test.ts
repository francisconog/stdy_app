import { describe, expect, it } from "vitest";
import { typedAnswer, withFigures } from "./QuestionEditor";

describe("withFigures", () => {
  it("points every figure path at its file, leaving other links alone", () => {
    const figures = [{ ref: "media/2026/a.png", url: "/media/questions/poscomp/2026/a.png" }];
    const text = "![](media/2026/a.png) and ![x](media/2026/a.png) [site](https://e.com)";
    expect(withFigures(text, figures)).toBe(
      "![](/media/questions/poscomp/2026/a.png) and ![x](/media/questions/poscomp/2026/a.png) [site](https://e.com)",
    );
  });
});

describe("typedAnswer", () => {
  it("stores numbers as numbers and blank text as none", () => {
    expect(typedAnswer("numeric", "0.5")).toBe(0.5);
    expect(typedAnswer("numeric", "1/2")).toBe("1/2");
    expect(typedAnswer("open", "  ")).toBeNull();
    expect(typedAnswer("open", "42")).toBe("42");
  });
  it("leaves letters and lists as they are", () => {
    expect(typedAnswer("single_choice", "B")).toBe("B");
    expect(typedAnswer("multiple_select", ["A", "C"])).toEqual(["A", "C"]);
  });
});
