"use client";

import { useMemo } from "react";
import { Bar, BarChart, CartesianGrid, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { format } from "date-fns";
import { CHART_AXIS, CHART_GRID, CHART_INK, STATUS } from "@/lib/charts/colors";
import { formatUsd } from "@/lib/format";
import { EmptyState } from "@/components/data/error-state";
import type { Trade } from "@/lib/api/types";

interface DayBucket {
  day: string;
  ts: number;
  buyUsd: number;
  sellUsd: number;
}

function bucketByDay(trades: Trade[]): DayBucket[] {
  const map = new Map<string, DayBucket>();
  for (const t of trades) {
    const day = t.block_time.slice(0, 10);
    const usd = t.usd_value ? Number(t.usd_value) : 0;
    if (!map.has(day)) {
      map.set(day, { day, ts: new Date(`${day}T00:00:00Z`).getTime(), buyUsd: 0, sellUsd: 0 });
    }
    const bucket = map.get(day)!;
    if (t.side === "buy") bucket.buyUsd += usd;
    else bucket.sellUsd += usd;
  }
  return [...map.values()].sort((a, b) => a.ts - b.ts);
}

function PressureTooltip({ active, payload }: { active?: boolean; payload?: { payload: DayBucket }[] }) {
  if (!active || !payload?.length) return null;
  const d = payload[0].payload;
  return (
    <div className="rounded-lg border border-border bg-popover px-3 py-2 text-xs shadow-xl">
      <p className="mb-1 font-medium text-popover-foreground">{format(new Date(d.ts), "MMM d, yyyy")}</p>
      <div className="grid grid-cols-2 gap-x-3 tabular-nums">
        <span className="text-muted-foreground">Buys</span>
        <span className="text-right" style={{ color: STATUS.good }}>
          {formatUsd(d.buyUsd, { compact: true })}
        </span>
        <span className="text-muted-foreground">Sells</span>
        <span className="text-right" style={{ color: STATUS.critical }}>
          {formatUsd(d.sellUsd, { compact: true })}
        </span>
      </div>
    </div>
  );
}

export function BuySellPressure({ trades }: { trades: Trade[] }) {
  const buckets = useMemo(() => bucketByDay(trades), [trades]);

  const totals = useMemo(() => {
    const buy = buckets.reduce((s, b) => s + b.buyUsd, 0);
    const sell = buckets.reduce((s, b) => s + b.sellUsd, 0);
    const total = buy + sell;
    return { buy, sell, buyPct: total > 0 ? (buy / total) * 100 : 50, sellPct: total > 0 ? (sell / total) * 100 : 50 };
  }, [buckets]);

  if (buckets.length === 0) {
    return (
      <EmptyState
        title="No trade data yet for this token"
        detail="Trades are indexed from wallet lookups — visit a wallet that holds this token to populate it."
      />
    );
  }

  const chartData = buckets.map((b) => ({ ...b, sellUsdNeg: -b.sellUsd }));
  const axisTick = { fill: CHART_INK.muted, fontSize: 11 };

  return (
    <div>
      <div
        className="mb-3 flex h-2.5 w-full overflow-hidden rounded-full"
        role="img"
        aria-label={`Buy pressure ${totals.buyPct.toFixed(0)}%, sell pressure ${totals.sellPct.toFixed(0)}%`}
      >
        <div style={{ width: `${totals.buyPct}%`, backgroundColor: STATUS.good }} />
        <div className="ml-0.5" style={{ width: `${totals.sellPct}%`, backgroundColor: STATUS.critical }} />
      </div>
      <div className="mb-2 flex justify-between text-xs text-muted-foreground">
        <span>
          Buys <span style={{ color: STATUS.good }}>{formatUsd(totals.buy, { compact: true })}</span>
        </span>
        <span>
          Sells <span style={{ color: STATUS.critical }}>{formatUsd(totals.sell, { compact: true })}</span>
        </span>
      </div>
      <div className="h-56">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={chartData} stackOffset="sign" margin={{ top: 4, right: 8, left: 0, bottom: 0 }}>
            <CartesianGrid stroke={CHART_GRID} vertical={false} />
            <XAxis
              dataKey="ts"
              type="number"
              domain={["dataMin", "dataMax"]}
              tickFormatter={(v) => format(new Date(v), "MMM d")}
              tick={axisTick}
              stroke={CHART_AXIS}
              axisLine={{ stroke: CHART_AXIS }}
              tickLine={false}
            />
            <YAxis
              tick={axisTick}
              stroke={CHART_AXIS}
              axisLine={false}
              tickLine={false}
              tickFormatter={(v) => formatUsd(Math.abs(Number(v)), { compact: true })}
              width={56}
            />
            <ReferenceLine y={0} stroke={CHART_AXIS} />
            <Tooltip content={<PressureTooltip />} cursor={{ fill: CHART_GRID, opacity: 0.4 }} />
            <Bar dataKey="buyUsd" stackId="pressure" fill={STATUS.good} radius={[3, 3, 0, 0]} isAnimationActive={false} />
            <Bar dataKey="sellUsdNeg" stackId="pressure" fill={STATUS.critical} radius={[0, 0, 3, 3]} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
