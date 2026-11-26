import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { Markdown } from "./Markdown";

const render = (md: string) => renderToStaticMarkup(<Markdown>{md}</Markdown>);

describe("colors, highlights and underlines (rehypeInlineStyles)", () => {
  it("renders the palette's tags, also inside and around emphasis", () => {
    expect(render('<span class="c-red">vermelho</span> e <mark class="hl-yellow">amarelo</mark>')).toContain(
      '<p><span class="c-red">vermelho</span> e <mark class="hl-yellow">amarelo</mark></p>',
    );
    expect(render('**<span class="c-red">termo</span>** e <u>sublinhado</u>')).toContain(
      '<strong><span class="c-red">termo</span></strong> e <u>sublinhado</u>',
    );
    expect(render('<mark class="hl-cyan">linha **2**</mark>')).toContain(
      '<mark class="hl-cyan">linha <strong>2</strong></mark>',
    );
  });

  it("works in table cells", () => {
    const html = render('| a | b |\n| --- | --- |\n| <mark class="hl-green">x</mark> | y |');
    expect(html).toContain('<td><mark class="hl-green">x</mark></td>');
  });

  it("shows any other HTML as text, as before", () => {
    for (const md of ['<span style="color:red">x</span>', '<mark class="hl-evil">x</mark>', "<script>alert(1)</script>",
      '<span class="c-red" onclick="x()">x</span>', '<img src=x onerror="alert(1)">']) {
      const html = render(md);
      expect(html).not.toMatch(/<(span|mark|script|img)[ >]/);
      expect(html).toContain("&lt;");
    }
  });

  it("drops a tag whose partner is missing, keeping the text", () => {
    expect(render('<mark class="hl-yellow">sem fim')).toBe('<div class="markdown"><p>sem fim</p></div>');
    expect(render("sem começo</u> aqui")).toBe('<div class="markdown"><p>sem começo aqui</p></div>');
  });
});
