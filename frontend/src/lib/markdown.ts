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

/**
 * Colors, highlights and underlines (from Anki decks: backend/ingest/sources/anki_cards/apkg.py). Raw HTML is never
 * rendered (react-markdown shows it as text), except these exact tags, which this rehype plugin turns into
 * elements: `<span class="c-red">`, `<mark class="hl-yellow">` and `<u>`, with their closing tags, from a fixed
 * palette (styles.css draws each one in both themes). Anything else stays text. A tag whose partner is missing (cut
 * off, or split by emphasis) is dropped: the color is lost, nothing odd is shown.
 */
const TEXT_COLORS = new Set(["red", "orange", "green", "blue", "purple"]);
const HIGHLIGHTS = new Set(["yellow", "orange", "green", "cyan", "blue", "purple", "red", "gray"]);
const OPENING = /^<(?:(u)|(span) class="c-([a-z]+)"|(mark) class="hl-([a-z]+)")>$/;
const CLOSING = /^<\/(u|span|mark)>$/;

function opening(raw: string): { tagName: string; className?: string } | null {
  const m = OPENING.exec(raw);
  if (!m) return null;
  if (m[1]) return { tagName: "u" };
  if (m[2] && TEXT_COLORS.has(m[3])) return { tagName: "span", className: `c-${m[3]}` };
  if (m[4] && HIGHLIGHTS.has(m[5])) return { tagName: "mark", className: `hl-${m[5]}` };
  return null;
}

type HastNode = TreeNode & { properties?: Record<string, unknown> };

function nest(children: HastNode[]): HastNode[] {
  const root: HastNode[] = [];
  const open: { element: HastNode; into: HastNode[] }[] = [];
  let into = root;
  for (const child of children) {
    if (child.type === "raw") {
      const tag = opening(child.value ?? "");
      if (tag) {
        const element: HastNode = {
          type: "element",
          tagName: tag.tagName,
          properties: tag.className ? { className: [tag.className] } : {},
          children: [],
        };
        into.push(element);
        open.push({ element, into });
        into = element.children!;
        continue;
      }
      const closing = CLOSING.exec(child.value ?? "");
      if (closing) {
        const at = open.map((o) => o.element.tagName).lastIndexOf(closing[1]);
        if (at >= 0) into = open.splice(at)[0].into; // also closes anything left open inside it
        continue; // a closing tag without its opening one: dropped
      }
    }
    if (child.children) child.children = nest(child.children);
    into.push(child);
  }
  for (const { element, into: parent } of open.reverse()) {
    // never closed: unwrap, so the text keeps its place without the style
    const i = parent.indexOf(element);
    parent.splice(i, 1, ...(element.children ?? []));
  }
  return root;
}

export function rehypeInlineStyles() {
  return (tree: HastNode) => {
    if (tree.children) tree.children = nest(tree.children);
  };
}
