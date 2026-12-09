# stdy frontend

React + TypeScript + Vite. Server data with TanStack Query, routing with React Router, questions rendered with
react-markdown + remark-math + rehype-katex, icons from Lucide (`lucide-react`, through `src/components/Icon.tsx`). Types for the API are generated from Django's OpenAPI schema.

With Docker, `docker compose up -d` at the repo root runs it as the `frontend` service (http://localhost:5173).
Locally:

```bash
npm install
npm run dev        # http://localhost:5173; proxies /api, /media, /admin and /static to Django on :8000 (BACKEND_URL to change; not the admin while DEV_LAN_IP is set)
npm test           # unit tests (vitest)
npm run build      # type-check + production build into dist/
npm run gen:api    # after an API change: export openapi.json from Django and regenerate src/api/schema.d.ts
```

Needs Node 20.19+ (the devcontainer has Node 22). Log in with a Django user (`python manage.py createsuperuser`; the
accounts and their roles are in [backend/README.md](../backend/README.md#accounts-and-everyday-commands)).
**Text and languages.** Every piece of text lives in [src/i18n/en.ts](src/i18n/en.ts) and
[src/i18n/pt.ts](src/i18n/pt.ts): add a key to `en.ts`, then TypeScript asks for it in `pt.ts`; read it with
`const t = useT()` (`src/lib/lang.tsx`). Dates and numbers go through `useLocale()` / `useNumberFormat()`. The
server's error messages come in the same language (Accept-Language; see
[backend/README.md](../backend/README.md#translations)).

What every file does: [backend/docs/code-map.md](../backend/docs/code-map.md#frontend-frontend).
