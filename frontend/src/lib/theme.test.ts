import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const css = readFileSync(new URL("../styles.css", import.meta.url), "utf8");

/** The custom properties declared in the first block that follows `selector`. */
function tokens(selector: string): Record<string, string> {
  const start = css.indexOf(selector);
  expect(start, `${selector} not found in styles.css`).toBeGreaterThan(-1);
  const body = css.slice(css.indexOf("{", start) + 1, css.indexOf("}", start));
  return Object.fromEntries([...body.matchAll(/(--[\w-]+):\s*([^;]+);/g)].map((m) => [m[1], m[2].trim()]));
}

describe("themes in styles.css", () => {
  const light = tokens(":root {");
  const dark = tokens(':root[data-theme="dark"]');
  const systemDark = tokens(':root:not([data-theme="light"])');

  it("the explicit and system dark palettes are the same", () => {
    expect(systemDark).toEqual(dark);
  });

  it("the dark palette redefines every color of the light one", () => {
    const colors = Object.keys(light).filter((k) => k !== "--radius");
    expect(Object.keys(dark).sort()).toEqual(colors.sort());
  });
});
