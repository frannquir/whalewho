const ITEMS: { title: string; body: string }[] = [
  {
    title: "Postgres is a cache, not a dependency",
    body: "Every read path degrades to calling providers directly if the database is unreachable — readyz reports 'degraded' with HTTP 200 rather than taking the service out of rotation. Good for a small demo deployment; at scale I'd split that into an explicit read-through cache (Redis) in front of a real system-of-record, since 'always fall through to a live API call' doesn't hold up under real traffic.",
  },
  {
    title: "Circuit breaker and rate limiter are in-process",
    body: "Consecutive-failure counters, the token bucket, and the TTL cache all live in one process's memory and reset on restart. Fine for one instance; wrong for a horizontally-scaled deployment, where five replicas each keep their own view of a provider's health and can hammer an upstream that a sibling process already tripped a breaker for. At scale this state moves to Redis (or a shared circuit-breaker service) so the fleet acts as one client.",
  },
  {
    title: "Every chain terminates in fixtures",
    body: "This is a deliberate demo-ability choice — the API never hard-fails on an upstream outage, it degrades to committed snapshot data with meta.source and meta.stale making that visible. In production I'd keep the degrade-not-error philosophy but replace the fixture terminal with the last-known-good cached row, and alert on sustained snapshot-serving rather than silently absorbing it forever.",
  },
  {
    title: "No auth, no per-key rate limiting",
    body: "The API is open — CORS_ORIGINS=* and no API-key layer. Appropriate for a portfolio demo hitting a local backend. At scale: API keys or OAuth, per-key quotas ahead of the existing per-provider limiter, and moving the CORS policy from '*' to an explicit allowlist.",
  },
  {
    title: "Keyset pagination, no total counts",
    body: "Trade history pages via (block_time, signature) cursors rather than OFFSET — correct under concurrent writes, but it means the UI can't show 'page 3 of 40' or a total row count. I traded that UI convenience for pagination that doesn't skip or duplicate rows as new trades land, which is the right call for an activity feed.",
  },
  {
    title: "One scheduler, one process",
    body: "Trending refresh runs as an in-process asyncio task on a timer. It works for one replica; a second replica would double the refresh calls against providers. At scale this becomes a proper worker (e.g. a Celery/RQ beat job or a k8s CronJob) so refresh runs exactly once regardless of API replica count.",
  },
  {
    title: "No real-time push",
    body: "Prices update on TanStack Query's staleTime/refetch cadence, not a live feed — acceptable for candle data that closes on a fixed interval, less so for a trade tape. At scale I'd add a WebSocket or SSE channel for the trending ticker and recent-trades stream, backed by the same provider registry.",
  },
];

export function Tradeoffs() {
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      {ITEMS.map((item) => (
        <div key={item.title} className="rounded-lg border border-border p-4">
          <h3 className="text-sm font-semibold">{item.title}</h3>
          <p className="mt-1.5 text-sm text-muted-foreground">{item.body}</p>
        </div>
      ))}
    </div>
  );
}
