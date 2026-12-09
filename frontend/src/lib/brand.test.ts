import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { initial, previewStyle } from "./brand";

const css = readFileSync(new URL("../styles.css", import.meta.url), "utf8");

/** token → the --brand-* property it reads, in the first block after `selector`. */
function reads(selector: string): Record<string, string> {
  const start = css.indexOf(selector);
  const body = css.slice(css.indexOf("{", start) + 1, css.indexOf("}", start));
  return Object.fromEntries([...body.matchAll(/(--[\w-]+):\s*var\((--brand-[\w-]+),/g)].map((m) => [m[1], m[2]]));
}

describe("the brand page's preview", () => {
  // a palette whose every value names its own property: the preview must put each where the theme reads it
  const palette = Object.fromEntries(
    [...css.matchAll(/var\((--brand-[\w-]+),/g)].map((m) => [m[1], m[1]]),
  );

  it.each([
    ["light", ":root {"],
    ["dark", ':root[data-theme="dark"]'],
  ] as const)("sets the tokens the %s theme takes from a brand", (theme, selector) => {
    expect(previewStyle(palette, theme)).toEqual(reads(selector));
  });
});

describe("initial", () => {
  it("is the first letter or digit, in upper case: a brand's drawn icon, the account badge", () => {
    expect(initial("ana cursos")).toBe("A");
    expect(initial("  élio")).toBe("É");
    expect(initial("(2) Turma")).toBe("2");
    expect(initial("")).toBe("?");
  });
});
