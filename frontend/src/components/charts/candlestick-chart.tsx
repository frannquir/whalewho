"use client";

import { useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  Brush,
  CartesianGrid,
  Cell,
  ComposedChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { format } from "date-fns";
import { CHART_AXIS, CHART_GRID, CHART_INK, STATUS } from "@/lib/charts/colors";
import { formatUsd } from "@/lib/format";
import { useMediaQuery } from "@/lib/hooks/use-media-query";
import type { Candle } from "@/lib/api/types";

interface Datum {
  ts: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  wick: [number, number];
  body: [number, number];
  up: boolean;
}

function toDatum(c: Candle): Datum {
  const open = Number(c.open);
  const high = Number(c.high);
  const low = Number(c.low);
  const close = Number(c.close);
  return {
    ts: new Date(c.ts).getTime(),
    open,
    high,
    low,
    close,
    volume: c.volume_usd ? Number(c.volume_usd) : 0,
    wick: [low, high],
    body: [Math.min(open, close), Math.max(open, close)],
    up: close >= open,
  };
}

const INTERVAL_FORMAT: Record<string, string> = {
  "1m": "HH:mm",
  "5m": "HH:mm",
  "15m": "HH:mm",
  "1h": "MMM d HH:mm",
  "4h": "MMM d HH:mm",
  "1d": "MMM d",
};

function CandleBody(props: unknown) {
  const p = props as { x: number; y: number; width: number; height: number; payload: Datum };
  const color = p.payload.up ? STATUS.good : STATUS.critical;
  const w = Math.max(2, Math.min(p.width * 0.6, 14));
  const x = p.x + (p.width - w) / 2;
  return <rect x={x} y={p.y} width={w} height={Math.max(1, p.height)} fill={color} rx={1} />;
}

function CandleWick(props: unknown) {
  const p = props as { x: number; y: number; width: number; height: number; payload: Datum };
  const color = p.payload.up ? STATUS.good : STATUS.critical;
  const cx = p.x + p.width / 2;
  return <rect x={cx - 1} y={p.y} width={2} height={Math.max(1, p.height)} fill={color} />;
}

function OhlcTooltip({ active, payload }: { active?: boolean; payload?: { payload: Datum }[] }) {
  if (!active || !payload?.length) return null;
  const d = payload[0].payload;
  return (
    <div className="rounded-lg border border-border bg-popover px-3 py-2 text-xs shadow-xl">
      <p className="mb-1 font-medium text-popover-foreground">
        {format(new Date(d.ts), "MMM d, yyyy HH:mm")}
      </p>
      <div className="grid grid-cols-2 gap-x-3 gap-y-0.5 tabular-nums">
        <span className="text-muted-foreground">Open</span>
        <span className="text-right text-foreground">{formatUsd(d.open)}</span>
        <span className="text-muted-foreground">High</span>
        <span className="text-right text-foreground">{formatUsd(d.high)}</span>
        <span className="text-muted-foreground">Low</span>
        <span className="text-right text-foreground">{formatUsd(d.low)}</span>
        <span className="text-muted-foreground">Close</span>
        <span className="text-right font-medium" style={{ color: d.up ? STATUS.good : STATUS.critical }}>
          {formatUsd(d.close)}
        </span>
        <span className="text-muted-foreground">Volume</span>
        <span className="text-right text-foreground">{formatUsd(d.volume, { compact: true })}</span>
      </div>
    </div>
  );
}

export function CandlestickChart({ candles, interval }: { candles: Candle[]; interval: string }) {
  const data = useMemo(() => candles.map(toDatum), [candles]);
  const isDesktop = useMediaQuery("(min-width: 768px)");
  const [range, setRange] = useState<{ startIndex: number; endIndex: number } | null>(null);

  const sliced = useMemo(() => {
    if (!range) return data;
    return data.slice(range.startIndex, range.endIndex + 1);
  }, [data, range]);

  const tsFormat = INTERVAL_FORMAT[interval] ?? "MMM d HH:mm";
  const axisTick = { fill: CHART_INK.muted, fontSize: 11 };

  return (
    <div>
      <div className="h-72 sm:h-80">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={data} syncId="token-chart" syncMethod="value" margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
            <CartesianGrid stroke={CHART_GRID} vertical={false} />
            <XAxis
              dataKey="ts"
              type="number"
              domain={["dataMin", "dataMax"]}
              tickFormatter={(v) => format(new Date(v), tsFormat)}
              tick={axisTick}
              stroke={CHART_AXIS}
              axisLine={{ stroke: CHART_AXIS }}
              tickLine={false}
              minTickGap={40}
            />
            <YAxis
              domain={["auto", "auto"]}
              tick={axisTick}
              stroke={CHART_AXIS}
              axisLine={false}
              tickLine={false}
              width={72}
              tickFormatter={(v) => formatUsd(v, { compact: Math.abs(Number(v)) >= 1000 })}
            />
            <Tooltip content={<OhlcTooltip />} cursor={{ stroke: CHART_AXIS, strokeWidth: 1 }} />
            <Bar dataKey="wick" shape={CandleWick} isAnimationActive={false} />
            <Bar dataKey="body" shape={CandleBody} isAnimationActive={false} />
            {isDesktop && (
              <Brush
                dataKey="ts"
                height={24}
                stroke={CHART_AXIS}
                fill="transparent"
                travellerWidth={8}
                tickFormatter={(v) => format(new Date(v), tsFormat)}
                onChange={(r) => {
                  if (r.startIndex === undefined || r.endIndex === undefined) {
                    setRange(null);
                  } else {
                    setRange({ startIndex: r.startIndex, endIndex: r.endIndex });
                  }
                }}
              />
            )}
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <div className="h-16 sm:h-20">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={sliced} syncId="token-chart" syncMethod="value" margin={{ top: 0, right: 8, left: 0, bottom: 0 }}>
            <XAxis dataKey="ts" type="number" domain={["dataMin", "dataMax"]} hide />
            <YAxis hide domain={[0, "auto"]} />
            <Tooltip content={() => null} cursor={{ fill: CHART_GRID, opacity: 0.4 }} />
            <Bar dataKey="volume" isAnimationActive={false}>
              {sliced.map((d) => (
                <Cell key={d.ts} fill={d.up ? STATUS.good : STATUS.critical} fillOpacity={0.55} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
      <p className="mt-1 text-center text-xs text-muted-foreground sm:hidden">
        Pinch or use a larger screen to zoom the range
      </p>
      <span
        className="sr-only"
        role="img"
        aria-label={`Candlestick price chart with ${sliced.length} bars and a volume panel, ${interval} interval`}
      />
    </div>
  );
}
