/**
 * Light / dark mode. The preference is "system" (follow the OS), "light" or "dark", stored in localStorage.
 * It is applied as <html data-theme="light|dark"> (no attribute for "system"); styles.css defines both
 * palettes. public/boot.js applies the stored preference before the first paint, so there's no flash.
 */
import { useT } from "./lang";
import { Moon, Sun } from "lucide-react";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { Icon } from "../components/Icon";

export type ThemePreference = "system" | "light" | "dark";
export const THEME_KEY = "theme"; // same key as public/boot.js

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
  const OPTIONS: { value: ThemePreference; label: ReactNode; title: string }[] = [
    { value: "system", label: t.auto, title: t.autoTitle },
    { value: "light", label: <Icon icon={Sun} />, title: t.light },
    { value: "dark", label: <Icon icon={Moon} />, title: t.dark },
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
          aria-label={typeof o.label === "string" ? undefined : o.title} // an icon: the title names it
          onClick={() => setTheme(o.value)}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}
