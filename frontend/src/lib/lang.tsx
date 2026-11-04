/** Display language for taxonomy names (en/pt). The taxonomy stores both; questions keep their own language. */
import { createContext, useCallback, useContext, useState, type ReactNode } from "react";

export type Lang = "en" | "pt";
type Names = Record<string, string>;

const LangContext = createContext<{ lang: Lang; setLang: (l: Lang) => void }>({ lang: "en", setLang: () => {} });

function stored(): Lang {
  try {
    return localStorage.getItem("lang") === "pt" ? "pt" : "en";
  } catch {
    return "en";
  }
}

export function LangProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(stored);
  const setLang = useCallback((l: Lang) => {
    setLangState(l);
    try {
      localStorage.setItem("lang", l);
    } catch {
      /* private mode: keep it for this visit only */
    }
  }, []);
  return <LangContext.Provider value={{ lang, setLang }}>{children}</LangContext.Provider>;
}

export function useLang() {
  return useContext(LangContext);
}

/** Picks the name in the current language, falling back to English, then to any. */
export function useName() {
  const { lang } = useLang();
  return useCallback(
    (names: Names | undefined | null) => (names ? names[lang] ?? names.en ?? Object.values(names)[0] ?? "" : ""),
    [lang],
  );
}
