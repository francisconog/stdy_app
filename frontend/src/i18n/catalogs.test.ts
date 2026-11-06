import { describe, expect, it } from "vitest";
import { initialLang } from "../lib/lang";
import { en } from "./en";
import { pt } from "./pt";

/** Every leaf path with its type ("string", "function", "array"). */
function shape(obj: unknown, path = ""): Record<string, string> {
  if (Array.isArray(obj)) return { [path]: `array(${obj.length})` };
  if (obj && typeof obj === "object")
    return Object.assign({}, ...Object.entries(obj).map(([k, v]) => shape(v, path ? `${path}.${k}` : k)));
  return { [path]: typeof obj };
}

describe("catalogs", () => {
  it("Portuguese has exactly the keys of English, with the same kinds", () => {
    expect(shape(pt)).toEqual(shape(en)); // tsc checks this too; this catches casts
  });

  it("has no empty strings", () => {
    const empty = (c: object) =>
      Object.entries(shape(c)).filter(([k, kind]) => kind === "string" && k.split(".").reduce((o: any, p) => o[p], c) === "");
    expect([...empty(en), ...empty(pt)]).toEqual([]);
  });

  it("plurals", () => {
    expect([en.list.count(1, "card"), en.list.count(2, "card")]).toEqual(["1 card", "2 cards"]);
    expect([pt.list.count(1, "card"), pt.list.count(0, "question")]).toEqual(["1 cartão", "0 questões"]);
    expect(pt.home.flagged(3, "3")).toBe("3 questões marcadas");
  });
});

describe("initialLang", () => {
  it("keeps a saved choice, else follows the browser", () => {
    expect(initialLang("en", ["pt-BR"])).toBe("en");
    expect(initialLang(null, ["pt-BR", "en-US"])).toBe("pt");
    expect(initialLang(null, ["de-DE", "pt-PT"])).toBe("pt");
    expect(initialLang(null, ["en-GB", "pt-BR"])).toBe("en");
    expect(initialLang(null, ["fr-FR"])).toBe("en");
    expect(initialLang("xx", [])).toBe("en");
  });
});
