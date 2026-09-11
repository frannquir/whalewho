# WhaleWho — web

Next.js 16 App Router frontend for the WhaleWho API. See the [root README](../README.md)
for the system as a whole; this file covers only what is specific to the frontend.

## Running

```bash
npm install
npm run dev
```

The dev server expects an API at `NEXT_PUBLIC_API_URL` (default
`http://127.0.0.1:8000`). Copy `.env.example` to `.env.local` to point it elsewhere.
Nothing here needs the backend to have credentials — in demo mode it serves fixtures,
and the UI renders the `meta` block that says so.

## Scripts

| Script | Purpose |
| --- | --- |
| `npm run dev` | Dev server on :3000 |
| `npm run build` | Production build |
| `npm run lint` | ESLint |
| `npm test` | Vitest |
| `npm run gen:api` | Regenerate `src/lib/api/generated/schema.ts` from the running backend |

## Types are generated, not written

`src/lib/api/generated/schema.ts` is produced by `openapi-typescript` from the backend's
live `/openapi.json`. Do not hand-edit it — change the FastAPI schema, restart the
backend, and re-run `npm run gen:api`. That keeps drift between the two halves
impossible rather than merely unlikely.

## Data fetching

TanStack Query v5 throughout. Server components prefetch into a `QueryClient` and pass a
dehydrated cache through `HydrationBoundary`, so the first paint has real data and the
client takes over without a second round trip. Per-query stale times live in
`src/lib/query/stale-time.ts` and are deliberately matched to the backend's own cache
TTLs — refetching faster than the API refreshes just burns provider budget.

## Amounts

Never parse an amount with `Number()`. Raw base-unit balances exceed `2^53` routinely.
Everything numeric goes through `src/lib/format/amount.ts`, which is `decimal.js` all the
way down and takes strings from the API unchanged.
