function Box({
  x,
  y,
  w,
  h,
  title,
  subtitle,
  accent,
}: {
  x: number;
  y: number;
  w: number;
  h: number;
  title: string;
  subtitle?: string;
  accent?: string;
}) {
  return (
    <g>
      <rect
        x={x}
        y={y}
        width={w}
        height={h}
        rx={8}
        fill="var(--chart-surface)"
        stroke={accent ?? "var(--chart-axis)"}
        strokeWidth={1.5}
      />
      <text x={x + w / 2} y={y + h / 2 - (subtitle ? 6 : 0)} textAnchor="middle" fontSize={12} fontWeight={600} fill="var(--chart-ink)">
        {title}
      </text>
      {subtitle && (
        <text x={x + w / 2} y={y + h / 2 + 12} textAnchor="middle" fontSize={9.5} fill="var(--chart-ink-secondary)">
          {subtitle}
        </text>
      )}
    </g>
  );
}

function Arrow({ x1, y1, x2, y2, dashed }: { x1: number; y1: number; x2: number; y2: number; dashed?: boolean }) {
  return (
    <line
      x1={x1}
      y1={y1}
      x2={x2}
      y2={y2}
      stroke="var(--chart-axis)"
      strokeWidth={1.5}
      strokeDasharray={dashed ? "3 3" : undefined}
      markerEnd="url(#arrow)"
    />
  );
}

/** Static system diagram — the real request path, not a marketing simplification. */
export function SystemDiagram() {
  return (
    <div className="overflow-x-auto">
      <svg viewBox="0 0 920 360" className="min-w-[820px]" role="img" aria-label="System architecture: browser through Next.js, FastAPI, the provider registry with three ranked upstreams and a circuit breaker per provider, a Postgres TTL cache, and a fixture snapshot fallback that terminates every chain.">
        <defs>
          <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
            <path d="M0,0 L10,5 L0,10 z" fill="var(--chart-axis)" />
          </marker>
        </defs>

        <Box x={20} y={150} w={110} h={56} title="Browser" subtitle="React 19" accent="var(--series-1)" />
        <Arrow x1={130} y1={178} x2={190} y2={178} />

        <Box x={190} y={130} w={150} h={96} title="Next.js 16" subtitle="App Router · SSR + TanStack Query" accent="var(--series-1)" />
        <Arrow x1={340} y1={178} x2={400} y2={178} />

        <Box x={400} y={130} w={150} h={96} title="FastAPI" subtitle="/api/v1 · envelope + RFC 7807" accent="var(--series-2)" />

        <Arrow x1={475} y1={130} x2={475} y2={70} />
        <Box x={400} y={20} w={150} h={50} title="Postgres" subtitle="TTL cache, not a hard dependency" accent="var(--series-4)" />

        <Arrow x1={550} y1={178} x2={610} y2={178} />
        <Box x={610} y={130} w={150} h={96} title="Provider registry" subtitle="ranked chain + circuit breaker" accent="var(--series-2)" />

        <Arrow x1={685} y1={130} x2={685} y2={40} dashed />
        <Box x={610} y={4} w={150} h={36} title="DexScreener" subtitle="no key needed" />
        <Arrow x1={720} y1={178} x2={780} y2={110} />
        <Box x={790} y={80} w={110} h={40} title="Birdeye" subtitle="candles" />
        <Arrow x1={720} y1={178} x2={780} y2={200} />
        <Box x={790} y={180} w={110} h={40} title="Helius" subtitle="wallets" />

        <Arrow x1={685} y1={226} x2={685} y2={280} />
        <Box x={610} y={280} w={150} h={50} title="Fixture snapshot" subtitle="terminal — every chain ends here" accent="var(--status-warning)" />
      </svg>
    </div>
  );
}
