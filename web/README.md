# Lumen — web

Authority console (and, later, resident PWA + QR screen) for Lumen: Next.js 16 + React 19 +
TypeScript strict + Tailwind 4, Zustand (client state), TanStack Query (server state), MapLibre GL +
deck.gl (map), ECharts (charts), vitest + Testing Library (unit), Playwright (e2e).

## Stack

- `app/(ops)/console` — the authority console (real route). `app/(citizen)/` and `app/qr` are
  placeholder routes for S7/S9.
- `styles/tokens.css` — the design tokens (colours, type, spacing) ported verbatim from
  `docs/design/README.md`; no other colours belong in the console.
- `lib/api/` — a typed client generated from the live FastAPI OpenAPI schema (`npm run gen:api`) plus
  a thin `openapi-fetch` wrapper and TanStack Query hooks.
- `lib/store/` — the Zustand run store: a ring buffer of streamed `TickRecord`s, a pure playback
  reducer, and memoised selectors (map layer state, fleet strip, survival/capacity runway).
- `lib/map/` — MapLibre + deck.gl layer builders, the Esri-first/verified-vector-upgrade basemap
  logic, and the fixed marker geometry ported from `docs/design/canvas/build_realmap.py`.
- `components/` — `ui/` (design-system primitives), `console/` (shell chrome), `map/` (map panel,
  legend, layers box), `charts/` (ECharts wrappers).

## Environment

```bash
cp .env.example .env.local   # if not already present
```

- `NEXT_PUBLIC_API_URL` — the FastAPI base URL (default `http://localhost:8000`; run `make api` from
  the repo root first).
- `NEXT_PUBLIC_OFFLINE=1` — serves the basemap from a locally cached tile set under
  `public/basemap/` instead of the live OpenFreeMap/Esri services (see that directory's own notes —
  the tile cache itself is not yet populated for the full Tallinn extent).

## Scripts

| Script | What it does |
|---|---|
| `npm run dev` | Dev server (Turbopack) |
| `npm run build` | Production build |
| `npm run start` | Serve the production build |
| `npm run lint` | ESLint |
| `npx tsc --noEmit` | Type-check |
| `npm test` | vitest (formatters, colour scales, selectors, playback reducer, chart-band math) |
| `npm run test:e2e` | Playwright smoke test — needs `make api` running |
| `npm run gen:api` | Regenerate `lib/api/types.ts` from `$NEXT_PUBLIC_API_URL/openapi.json` |

## Screenshots

`node scripts/screenshot.mjs` (with `make api` and `npm run build && npm run start` both running)
captures `docs/design/screens/console-normal.png` and `console-emergency.png` at 1440×900@2x against
a real run, for comparing against the approved boards in `docs/design/png/`.
