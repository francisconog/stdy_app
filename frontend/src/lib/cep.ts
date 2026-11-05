/**
 * Brazilian address helpers: CEP lookup with ViaCEP (https://viacep.com.br, free, no key) and display formats.
 *
 * The lookup runs in the browser and sends ViaCEP only the 8 digits typed (no cookies, no referrer). Its answer is
 * untrusted data: only plain strings are taken, and they go into form fields (React escapes them), never into HTML.
 */

export type CepAddress = { street: string; district: string; city: string; state: string };

export function digits(value: string, max?: number): string {
  const d = value.replace(/\D/g, "");
  return max ? d.slice(0, max) : d;
}

/** "60020181" -> "60020-181" (partial input is left as typed digits). */
export function formatCep(value: string): string {
  const d = digits(value, 8);
  return d.length > 5 ? `${d.slice(0, 5)}-${d.slice(5)}` : d;
}

/** "85999990000" -> "(85) 99999-0000"; "8532220000" -> "(85) 3222-0000"; anything else as given. */
export function formatPhone(value: string): string {
  const d = digits(value);
  if (d.length === 11) return `(${d.slice(0, 2)}) ${d.slice(2, 7)}-${d.slice(7)}`;
  if (d.length === 10) return `(${d.slice(0, 2)}) ${d.slice(2, 6)}-${d.slice(6)}`;
  return value;
}

const text = (v: unknown): string => (typeof v === "string" ? v.slice(0, 150) : "");

/** The address of a CEP, or null when it doesn't exist (or ViaCEP can't be reached). */
export async function lookupCep(cep: string, signal?: AbortSignal): Promise<CepAddress | null> {
  const d = digits(cep);
  if (d.length !== 8) return null;
  try {
    const response = await fetch(`https://viacep.com.br/ws/${d}/json/`, {
      signal,
      credentials: "omit",
      referrerPolicy: "no-referrer",
    });
    if (!response.ok) return null;
    const data: Record<string, unknown> = await response.json();
    if (!data || data.erro) return null;
    return { street: text(data.logradouro), district: text(data.bairro), city: text(data.localidade), state: text(data.uf) };
  } catch {
    return null;
  }
}
