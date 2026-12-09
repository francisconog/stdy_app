/**
 * The brand of the host the app was opened on (GET /api/brand): its name, logo, icon and palette. The palette is a set
 * of --brand-* custom properties set on <html>, which styles.css reads with the platform's colors as fallback.
 * The last brand seen is kept in localStorage (per host, like all localStorage), and public/boot.js applies it
 * before the first paint, so a teacher's site doesn't flash the platform's colors. index.html links the host's
 * icon and manifest; once the brand is known, the links take its versioned icon (a new one shows at once).
 */
import { useEffect, type CSSProperties } from "react";
import { useBrand } from "../api/hooks";

export const BRAND_KEY = "brand"; // same key as public/boot.js
export const PLATFORM_NAME = "stdy";
const PLATFORM_TOPBAR = "#4c1c24"; // as in index.html and styles.css

type CachedBrand = { name: string; palette: Record<string, string> };

export function applyBrand(brand: CachedBrand) {
  const style = document.documentElement.style;
  for (const prop of Array.from(style)) if (prop.startsWith("--brand-")) style.removeProperty(prop);
  for (const [prop, value] of Object.entries(brand.palette)) if (prop.startsWith("--brand-")) style.setProperty(prop, value);
  const topbar = brand.palette["--brand-topbar-bg"] ?? PLATFORM_TOPBAR;
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", topbar);
  try {
    localStorage.setItem(BRAND_KEY, JSON.stringify({ name: brand.name, palette: brand.palette }));
  } catch {
    // private mode: the brand is applied after the first paint
  }
}

function cachedName(): string {
  try {
    return (JSON.parse(localStorage.getItem(BRAND_KEY) ?? "null") as CachedBrand | null)?.name ?? PLATFORM_NAME;
  } catch {
    return PLATFORM_NAME;
  }
}

/** The theme tokens a palette sets, for one theme (styles.css reads them from --brand-* on <html>): the brand page's
 * preview shows both themes at once, so it sets the tokens themselves on each mock. */
/** The first letter or digit of the name, in upper case (brands/icons.py, `initial`): a brand's drawn
 * icon, the account menu's badge. */
export function initial(name: string): string {
  return [...name].find((c) => /[\p{L}\p{N}]/u.test(c))?.toUpperCase() ?? "?";
}

export function previewStyle(palette: Record<string, string>, theme: "light" | "dark"): CSSProperties {
  const style: Record<string, string> = {};
  for (const token of ["accent", "accent-hover", "accent-contrast", "tag-bg", "tag-text"])
    if (palette[`--brand-${theme}-${token}`]) style[`--${token}`] = palette[`--brand-${theme}-${token}`];
  for (const token of ["topbar-bg", "topbar-text", "topbar-highlight", "topbar-highlight-text"])
    if (palette[`--brand-${token}`]) style[`--${token}`] = palette[`--brand-${token}`];
  return style as CSSProperties;
}

/** Keeps <html> in step with the host's brand. Rendered once, near the root. */
export function BrandSync() {
  const { data } = useBrand();
  useEffect(() => {
    if (!data) return;
    applyBrand(data);
    for (const rel of ["icon", "apple-touch-icon"])
      document.querySelector(`link[rel="${rel}"]`)?.setAttribute("href", data.icon_url);
  }, [data]);
  return null;
}

/** The name to show for the app: the brand's, or the platform's (the last one seen while loading). */
export function useBrandName(): string {
  return useBrand().data?.name ?? cachedName();
}

/**
 * The brand's logo, for a light or a dark background (nothing without a logo). Without a version for dark
 * backgrounds, the logo is drawn there as a light silhouette (styles.css, .logo-silhouette).
 */
export function BrandLogo({ dark, className }: { dark: boolean; className: string }) {
  const { data } = useBrand();
  if (!data?.logo_url) return null;
  const silhouette = dark && !data.logo_dark_url;
  return (
    <img
      className={silhouette ? `${className} logo-silhouette` : className}
      src={dark ? (data.logo_dark_url ?? data.logo_url) : data.logo_url}
      alt={data.name}
    />
  );
}
