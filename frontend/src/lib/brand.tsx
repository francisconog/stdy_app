/**
 * The brand of the host the app was opened on (GET /api/brand): its name, logo and palette. The palette is a set
 * of --brand-* custom properties set on <html>, which styles.css reads with the platform's colors as fallback.
 * The last brand seen is kept in localStorage (per host, like all localStorage), and index.html applies it
 * before the first paint, so a teacher's site doesn't flash the platform's colors.
 */
import { useEffect } from "react";
import { useBrand } from "../api/hooks";

export const BRAND_KEY = "brand"; // same key as the inline script in index.html
export const PLATFORM_NAME = "stdy";

type CachedBrand = { name: string; palette: Record<string, string> };

export function applyBrand(brand: CachedBrand) {
  const style = document.documentElement.style;
  for (const prop of Array.from(style)) if (prop.startsWith("--brand-")) style.removeProperty(prop);
  for (const [prop, value] of Object.entries(brand.palette)) if (prop.startsWith("--brand-")) style.setProperty(prop, value);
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

/** Keeps <html> in step with the host's brand. Rendered once, near the root. */
export function BrandSync() {
  const { data } = useBrand();
  useEffect(() => {
    if (data) applyBrand(data);
  }, [data]);
  return null;
}

/** The name to show for the app: the brand's, or the platform's (the last one seen while loading). */
export function useBrandName(): string {
  return useBrand().data?.name ?? cachedName();
}

/** The brand's logo URL, if it has one. */
export function useBrandLogo(): string | null {
  return useBrand().data?.logo_url ?? null;
}
