/**
 * Adapts question markdown (extracted from PDFs) before rendering:
 *
 * - Lines indented with 2+ spaces are pseudocode, aligned math or layout from the PDF. In Markdown, 4+ spaces
 *   would make them a code block and single newlines would merge them into one paragraph, so their
 *   indentation is kept with non-breaking spaces and they end with a hard line break (as does the line
 *   right before an indented block). Prose wrapped across lines is left alone.
 * - "R$" (Brazilian currency) is escaped so remark-math doesn't read it as the start of inline math.
 *
 * $$...$$ blocks, fenced code, tables and list items are not touched.
 *
 * Tables: a GFM cell is one line, so the ingest joins the lines of a cell with CELL_BREAK (Anki tables, see
 * backend/ingest/sources/anki_cards/apkg.py); `withCellBreaks` turns them back into line breaks. A table without
 * a header row gets an empty one in GFM, which `isBlank` lets the renderer drop.
 */
import { Children, createElement, type ReactNode } from "react";

const INDENTED = /^( {2,}|\t+)(?=\S)/;
const LIST_ITEM = /^([-*+]|\d+[.)])\s/;
const NBSP = String.fromCharCode(0xa0); // non-breaking space

export function prepareMarkdown(source: string): string {
  const lines = source.split("\n");
  const out: string[] = [];
  let inMath = false;
  let inFence = false;

  lines.forEach((raw, i) => {
    const trimmed = raw.trim();
    if (trimmed.startsWith("```")) {
      inFence = !inFence;
      out.push(raw);
      return;
    }
    const togglesMath = (raw.match(/\$\$/g) ?? []).length % 2 === 1;
    if (inFence || inMath || togglesMath) {
      out.push(raw);
      if (togglesMath) inMath = !inMath;
      return;
    }

    let line = raw.replace(/R\$/g, "R\\$");
    const special = trimmed.startsWith("|") || LIST_ITEM.test(trimmed);
    const indent = INDENTED.exec(line);
    const next = lines[i + 1] ?? "";
    const nextIsIndented = INDENTED.test(next) && !next.trim().startsWith("|") && !LIST_ITEM.test(next.trim());

    if (indent && !special) {
      const width = indent[1].replace(/\t/g, "    ").length;
      line = NBSP.repeat(width) + line.trimStart() + "  ";
    } else if (nextIsIndented && trimmed && !special) {
      line += "  ";
    }
    out.push(line);
  });
  return out.join("\n");
}

export const CELL_BREAK = String.fromCharCode(0x2028); // LINE SEPARATOR: never in PDF text
const CELL_BREAK_RUN = new RegExp(`\\s*${CELL_BREAK}\\s*`);

/** A table cell's children with CELL_BREAK as <br> (the ingest keeps it outside emphasis and links). */
export function withCellBreaks(children: ReactNode): ReactNode {
  return Children.map(children, (child) => {
    if (typeof child !== "string" || !child.includes(CELL_BREAK)) return child;
    return child.split(CELL_BREAK_RUN).flatMap((part, i) => (i ? [createElement("br", { key: i }), part] : [part]));
  });
}

export type TreeNode = { type: string; tagName?: string; value?: string; children?: TreeNode[] };

/** The node (an HTML syntax tree node, e.g. a table header) has no text and no image. */
export function isBlank(node: TreeNode): boolean {
  if (node.type === "text") return !(node.value ?? "").trim();
  if (node.type === "element" && node.tagName === "img") return false;
  return (node.children ?? []).every(isBlank);
}
