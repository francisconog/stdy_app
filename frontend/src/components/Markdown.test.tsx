import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { CELL_BREAK } from "../lib/markdown";
import { Markdown } from "./Markdown";

const require = createRequire(import.meta.url);
const B = ` ${CELL_BREAK} `; // as the Anki ingest writes it

describe("Markdown tables", () => {
  it("renders lines inside cells as line breaks, with emphasis that ends in punctuation", () => {
    const md = `| EFEITOS | PENAS |\n| --- | --- |\n| - **indenizar o dano;**${B}• juiz fixa o valor | **prazo:**${B}1 a 6 meses |`;
    const html = renderToStaticMarkup(<Markdown>{md}</Markdown>);
    expect(html).toContain("<th>EFEITOS</th>");
    expect(html).toContain("<td>- <strong>indenizar o dano;</strong><br/>• juiz fixa o valor</td>");
    expect(html).toContain("<td><strong>prazo:</strong><br/>1 a 6 meses</td>");
  });

  it("drops an empty header row (tables whose first row isn't a header)", () => {
    const html = renderToStaticMarkup(<Markdown>{"|  |  |\n| --- | --- |\n| **AÇÃO PENAL:** | Pública |"}</Markdown>);
    expect(html).not.toContain("<thead");
    expect(html).toContain("<td><strong>AÇÃO PENAL:</strong></td><td>Pública</td>");
  });

  it("keeps ordinary tables as they were", () => {
    const html = renderToStaticMarkup(<Markdown>{"| a | b |\n|---|---|\n| 1 | 2 |"}</Markdown>);
    expect(html).toContain("<thead><tr><th>a</th><th>b</th></tr></thead>");
    expect(html).not.toContain("<br/>");
  });
});

describe("Markdown math", () => {
  it("styles what KaTeX renders: the stylesheet comes from the same KaTeX as the renderer", () => {
    // rehype-katex 7 renders with KaTeX 0.16; the 0.19 stylesheet renamed .overline to .katex-overline, so
    // \overline bars (POSCOMP 2026 Q32) lost their border and vanished
    const html = renderToStaticMarkup(<Markdown>{"$A\\overline{BC}$"}</Markdown>);
    const [, wrapper] = html.match(/class="mord ([\w-]*overline)"/) ?? [];
    const css = readFileSync(require.resolve("katex/dist/katex.css"), "utf8");
    expect(wrapper).toBeTruthy();
    expect(css).toContain(`.katex .${wrapper} .overline-line`);
  });
});
