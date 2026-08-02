# Solana Analytics

Multi-provider Solana market and wallet analytics: trending tokens, token overview and
candles, wallet holdings and trade history. The part I actually care about is the
provider fallthrough chain — Birdeye → DexScreener → committed fixtures. Every response
carries a `meta` block naming the provider that answered, whether it was a cache hit, and
whether the data is stale, so a degraded demo is never indistinguishable from a working
one. If `meta.source` is `snapshot`, you are looking at fixtures, and `meta.degraded_from`
tells you what was tried first.

## Stack

**Backend** — FastAPI, async SQLAlchemy, Postgres, Alembic, pydantic-settings.
**Frontend** — Next.js 16 App Router, TypeScript strict, Tailwind v4, shadcn/ui, TanStack Query v5, Recharts.

## Quickstart

```bash
# API on :8000 — boots into demo mode with zero credentials
cd backend
pip install -e .
uvicorn app.main:app --reload

# UI on :3000
cd frontend
npm install
npm run dev
```

Interactive schema at http://127.0.0.1:8000/docs. `docker compose up` at the root instead
brings up Postgres plus the API with `DEMO_MODE=false`, which exercises the real
persistence path.

## Configuration

Everything is optional — a fresh clone runs with no `.env`. See `backend/.env.example` for
the full list.

- `DEMO_MODE` (default `true`) — no live provider is called; every endpoint serves fixtures.
- `DEMO_MODE=false` with **no keys at all** still gives you live trending and token
  overview through DexScreener, which needs no credentials. Candles and wallet endpoints
  fall back to fixtures.
- `BIRDEYE_API_KEY` adds real candles. `HELIUS_API_KEY` adds real wallet data.
- Frontend reads `NEXT_PUBLIC_API_URL` (defaults to `http://127.0.0.1:8000`).

## Rate limits

| Provider | Free-tier ceiling | Configured throttle |
| --- | --- | --- |
| DexScreener | 300 req/min (token endpoints), 60 req/min (boosts) | 4 req/s, burst 8 |
| Birdeye | ~1 req/s | 1 req/s, burst 2 |
| Helius | 2 req/s | 2 req/s, burst 4 |

These sit deliberately under the published ceilings — a portfolio demo has no reason to
ride the limit — and are backed by a circuit breaker (5 failures opens it for 60s) and TTL
caching on every provider call.

The API itself is unauthenticated and unthrottled. That is a deliberate choice so a
reviewer can `curl` it without ceremony, not an oversight.

## Design notes

- Every response is `{ data, meta }`; `meta.source` names the provider that answered.
- Amounts are JSON strings, not numbers — raw base-unit values routinely exceed 2^53.
- Pagination is keyset, never `OFFSET`.
- Errors are RFC 7807 `application/problem+json` carrying the `request_id` from the logs.
- Postgres is a cache, not a dependency — it can be down and the API still serves.
- Frontend types are generated from the live OpenAPI schema (`npm run gen:api`), never hand-written.

## Layout

```
backend/       FastAPI service, providers, Alembic migrations, tests
frontend/      Next.js app (/, /token/[mint], /wallet/[address], /architecture)
compose.yaml   Postgres + API
```

The running app has an `/architecture` page with the full system diagram and live
per-provider health — that is the up-to-date version, not this file.
