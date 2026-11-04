import { describe, expect, it } from "vitest";
import { isValidElement } from "react";
import { CELL_BREAK, isBlank, prepareMarkdown, type TreeNode, withCellBreaks } from "./markdown";

const NBSP = String.fromCharCode(0xa0); // non-breaking space

describe("prepareMarkdown", () => {
  it("keeps pseudocode lines and indentation instead of a code block or one paragraph", () => {
    const src = "Considere:\n\nALGO(A, n):\n  se n ≤ 1: retorne\n      ALGO(A, ⌊n/2⌋)\n\nQual é?";
    expect(prepareMarkdown(src).split("\n")).toEqual([
      "Considere:",
      "",
      "ALGO(A, n):  ",
      `${NBSP.repeat(2)}se n ≤ 1: retorne  `,
      `${NBSP.repeat(6)}ALGO(A, ⌊n/2⌋)  `,
      "",
      "Qual é?",
    ]);
  });

  it("leaves wrapped prose, math blocks, tables and lists alone", () => {
    const prose = "uma linha quebrada\npelo PDF continua";
    expect(prepareMarkdown(prose)).toBe(prose);
    const math = "$$\n    \\begin{cases} x \\\\ y \\end{cases}\n$$";
    expect(prepareMarkdown(math)).toBe(math);
    const table = "| a | b |\n|---|---|\n|  1 | 2 |";
    expect(prepareMarkdown(table)).toBe(table);
    const list = "- one\n  - nested";
    expect(prepareMarkdown(list)).toBe(list);
  });

  it("escapes Brazilian currency but keeps inline math", () => {
    expect(prepareMarkdown("custa R$ 10,00 e $x^2$")).toBe("custa R\\$ 10,00 e $x^2$");
  });
});

describe("table cells", () => {
  it("turns CELL_BREAK into line breaks and leaves other children alone", () => {
    const parts = withCellBreaks([`- um ${CELL_BREAK} - dois`, <b key="b">x</b>, "fim"]) as unknown[];
    expect(parts.filter((p) => typeof p === "string")).toEqual(["- um", "- dois", "fim"]);
    expect(parts.filter((p) => isValidElement(p)).map((p) => (p as { type: string }).type)).toEqual(["br", "b"]);
  });

  it("knows a header row with no text or image is blank", () => {
    const cell = (children: TreeNode[]): TreeNode => ({ type: "element", tagName: "th", children });
    const row = (cells: TreeNode[]): TreeNode => ({
      type: "element",
      tagName: "thead",
      children: [{ type: "element", tagName: "tr", children: cells }],
    });
    expect(isBlank(row([cell([]), cell([{ type: "text", value: " " }])]))).toBe(true);
    expect(isBlank(row([cell([]), cell([{ type: "text", value: "PENAS" }])]))).toBe(false);
    expect(isBlank(row([cell([{ type: "element", tagName: "img", children: [] }])]))).toBe(false);
  });
});
