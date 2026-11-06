/**
 * Light / dark mode. The preference is "system" (follow the OS), "light" or "dark", stored in localStorage.
 * It is applied as <html data-theme="light|dark"> (no attribute for "system"); styles.css defines both
 * palettes. index.html applies the stored preference before the first paint, so there's no flash.
 */
import { useT } from "./lang";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";

export type ThemePreference = "system" | "light" | "dark";
export const THEME_KEY = "theme"; // same key as the inline script in index.html

const ThemeContext = createContext<{ theme: ThemePreference; setTheme: (t: ThemePreference) => void }>({
  theme: "system",
  setTheme: () => {},
});

function stored(): ThemePreference {
  try {
    const value = localStorage.getItem(THEME_KEY);
    return value === "light" || value === "dark" ? value : "system";
  } catch {
    return "system";
  }
}

export function applyTheme(theme: ThemePreference) {
  const root = document.documentElement;
  if (theme === "system") root.removeAttribute("data-theme");
  else root.setAttribute("data-theme", theme);
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, setThemeState] = useState<ThemePreference>(stored);
  useEffect(() => applyTheme(theme), [theme]);
  const setTheme = useCallback((t: ThemePreference) => {
    setThemeState(t);
    try {
      if (t === "system") localStorage.removeItem(THEME_KEY);
      else localStorage.setItem(THEME_KEY, t);
    } catch {
      /* private mode: keep it for this visit only */
    }
  }, []);
  return <ThemeContext.Provider value={{ theme, setTheme }}>{children}</ThemeContext.Provider>;
}

export function useTheme() {
  return useContext(ThemeContext);
}

export function ThemeToggle() {
  const { theme, setTheme } = useTheme();
  const t = useT().theme;
  const OPTIONS: { value: ThemePreference; label: string; title: string }[] = [
    { value: "system", label: t.auto, title: t.autoTitle },
    { value: "light", label: "☀", title: t.light },
    { value: "dark", label: "☾", title: t.dark },
  ];
  return (
    <div className="segmented" role="radiogroup" aria-label={t.label}>
      {OPTIONS.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={theme === o.value}
          className={theme === o.value ? "active" : ""}
          title={o.title}
          onClick={() => setTheme(o.value)}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}
