/**
 * Typed API client. Types come from the backend's OpenAPI schema (`npm run gen:api`), so a backend change
 * that breaks the frontend shows up as a TypeScript error.
 *
 * Auth is Django's session cookie (same origin; Vite proxies /api in development). Unsafe requests carry the
 * CSRF token from the `csrftoken` cookie in the X-CSRFToken header. Every request names the app's language
 * (Accept-Language), so the server's messages come back in it.
 */
import createClient, { type Middleware } from "openapi-fetch";
import { currentLang, LOCALES } from "../lib/lang";
import type { components, paths } from "./schema";

export type Schemas = components["schemas"];

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    /** What's wrong by field, when the server says (a form's 422, e.g. the brand page). */
    public fields: Record<string, string> = {},
  ) {
    super(message);
  }
}

function readCookie(name: string): string | undefined {
  const entry = document.cookie.split("; ").find((c) => c.startsWith(`${name}=`));
  return entry ? decodeURIComponent(entry.slice(name.length + 1)) : undefined;
}

const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

const csrf: Middleware = {
  async onRequest({ request }) {
    if (SAFE_METHODS.has(request.method)) return request;
    let token = readCookie("csrftoken");
    if (!token) {
      await fetch("/api/auth/csrf", { credentials: "same-origin" }); // sets the cookie
      token = readCookie("csrftoken");
    }
    if (token) request.headers.set("X-CSRFToken", token);
    return request;
  },
};

const language: Middleware = {
  onRequest({ request }) {
    request.headers.set("Accept-Language", LOCALES[currentLang()]);
    return request;
  },
};

export const api = createClient<paths>({ baseUrl: "", credentials: "same-origin" });
api.use(csrf, language);

/** Returns the data of a successful response, or throws an ApiError with the server's message. */
export async function unwrap<T>(
  call: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const { data, error, response } = await call;
  if (error !== undefined || !response.ok) {
    const { detail, fields } = (error ?? {}) as { detail?: unknown; fields?: Record<string, string> };
    const message = typeof detail === "string" ? detail : `${response.status} ${response.statusText}`;
    throw new ApiError(response.status, message, fields ?? {});
  }
  return data as T;
}
