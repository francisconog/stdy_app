/**
 * The app's language (en/pt): its text (i18n/en.ts, i18n/pt.ts), dates and numbers, taxonomy names, and the
 * server's messages (sent as Accept-Language, api/client.ts). The first visit follows the browser's language;
 * the EN/PT switch changes it and is remembered. Question and flashcard content keeps its own language.
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { en, type Messages } from "../i18n/en";
import { pt } from "../i18n/pt";

export type Lang = "en" | "pt";
type Names = Record<string, string>;

export const LANGS: Lang[] = ["en", "pt"];
const CATALOGS: Record<Lang, Messages> = { en, pt };
/** BCP 47 tags: dates and numbers (Intl), <html lang>, Accept-Language. */
export const LOCALES: Record<Lang, string> = { en: "en-US", pt: "pt-BR" };
const KEY = "lang";

/** The saved choice, else the browser's language (Portuguese for any pt-*), else English. */
export function initialLang(saved: string | null, browser: readonly string[]): Lang {
  if (saved === "en" || saved === "pt") return saved;
  const first = browser.find((l) => /^(pt|en)\b/i.test(l));
  return first?.toLowerCase().startsWith("pt") ? "pt" : "en";
}

function stored(): string | null {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

let current: Lang = initialLang(stored(), typeof navigator === "undefined" ? [] : navigator.languages ?? [navigator.language]);

/** The language outside React (the API client's Accept-Language). */
export function currentLang(): Lang {
  return current;
}

export function messages(lang: Lang): Messages {
  return CATALOGS[lang];
}

const LangContext = createContext<{ lang: Lang; setLang: (l: Lang) => void }>({ lang: current, setLang: () => {} });

export function LangProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(current);
  const setLang = useCallback((l: Lang) => {
    current = l;
    setLangState(l);
    try {
      localStorage.setItem(KEY, l);
    } catch {
      /* private mode: keep it for this visit only */
    }
  }, []);
  useEffect(() => {
    document.documentElement.lang = LOCALES[lang];
  }, [lang]);
  return <LangContext.Provider value={{ lang, setLang }}>{children}</LangContext.Provider>;
}

export function useLang() {
  return useContext(LangContext);
}

/** The text of the app in the current language. */
export function useT(): Messages {
  return CATALOGS[useLang().lang];
}

/** The current language's locale tag, for Intl (dates, numbers). */
export function useLocale(): string {
  return LOCALES[useLang().lang];
}

/** Numbers in the current language (1,234 / 1.234). */
export function useNumberFormat(): Intl.NumberFormat {
  const locale = useLocale();
  return useMemo(() => new Intl.NumberFormat(locale), [locale]);
}

/** Picks the name in the current language, falling back to English, then to any. */
export function useName() {
  const { lang } = useLang();
  return useCallback(
    (names: Names | undefined | null) => (names ? names[lang] ?? names.en ?? Object.values(names)[0] ?? "" : ""),
    [lang],
  );
}

/** The EN/PT switch (top bar and login page). */
export function LangToggle() {
  const { lang, setLang } = useLang();
  const t = useT();
  return (
    <div className="segmented" role="group" aria-label={t.nav.language}>
      {LANGS.map((l) => (
        <button key={l} type="button" className={l === lang ? "active" : ""} aria-pressed={l === lang}
          lang={LOCALES[l]} onClick={() => setLang(l)}>
          {l.toUpperCase()}
        </button>
      ))}
    </div>
  );
}
