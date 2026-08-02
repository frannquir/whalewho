"use client";

import { useMemo } from "react";
import { ResponsiveContainer, Tooltip, Treemap } from "recharts";
import { CHART_INK, STATUS } from "@/lib/charts/colors";
import { formatUsd, formatPercent } from "@/lib/format";
import type { HoldingWithChange } from "@/lib/query/hooks/holdings-with-change";

interface Cell {
  name: string;
  size: number;
  change: number | null;
  isOther: boolean;
  pctOfPortfolio: number;
  [key: string]: unknown;
}

const NEUTRAL = "var(--chart-axis)";

function cellColor(change: number | null, isOther: boolean): string {
  if (isOther || change === null) return NEUTRAL;
  if (change === 0) return NEUTRAL;
  const magnitude = Math.min(Math.abs(change) / 20, 1); // clamp: +-20% = full intensity
  const base = change > 0 ? STATUS.good : STATUS.critical;
  // Blend toward the neutral surface for small moves so intensity carries magnitude.
  return `color-mix(in oklch, ${base} ${30 + magnitude * 70}%, var(--chart-surface))`;
}

function TreemapCell(props: unknown) {
  const p = props as { x: number; y: number; width: number; height: number; payload?: Cell; name?: string };
  const cell = p.payload;
  if (!cell || p.width < 2 || p.height < 2) return null;
  const showLabel = p.width > 56 && p.height > 32;
  return (
    <g>
      <rect
        x={p.x + 1}
        y={p.y + 1}
        width={Math.max(0, p.width - 2)}
        height={Math.max(0, p.height - 2)}
        fill={cellColor(cell.change, cell.isOther)}
        rx={3}
      />
      {showLabel && (
        <>
          <text x={p.x + 8} y={p.y + 18} fontSize={12} fontWeight={600} fill={CHART_INK.primary}>
            {cell.name}
          </text>
          {!cell.isOther && cell.change !== null && (
            <text
              x={p.x + 8}
              y={p.y + 34}
              fontSize={11}
              fill={cell.change >= 0 ? STATUS.good : STATUS.critical}
            >
              {formatPercent(cell.change)}
            </text>
          )}
        </>
      )}
    </g>
  );
}

function TreemapTooltip({ active, payload }: { active?: boolean; payload?: { payload: Cell }[] }) {
  if (!active || !payload?.length) return null;
  const c = payload[0].payload;
  return (
    <div className="rounded-lg border border-border bg-popover px-3 py-2 text-xs shadow-xl">
      <p className="font-medium text-popover-foreground">{c.name}</p>
      <p className="mt-0.5 tabular-nums text-muted-foreground">
        {formatUsd(c.size)} · {c.pctOfPortfolio.toFixed(1)}% of portfolio
      </p>
      {!c.isOther && c.change !== null && (
        <p className="mt-0.5" style={{ color: c.change >= 0 ? STATUS.good : STATUS.critical }}>
          {formatPercent(c.change)} (24h)
        </p>
      )}
    </div>
  );
}

export function HoldingsTreemap({ holdings }: { holdings: HoldingWithChange[] }) {
  const cells = useMemo<Cell[]>(() => {
    const priced = holdings.filter((h) => h.value_usd !== null && h.value_usd !== undefined);
    const total = priced.reduce((s, h) => s + Number(h.value_usd), 0);
    if (total <= 0) return [];

    const main: Cell[] = [];
    let otherTotal = 0;
    for (const h of priced) {
      const value = Number(h.value_usd);
      const pct = (value / total) * 100;
      if (pct < 1) {
        otherTotal += value;
        continue;
      }
      main.push({
        name: h.symbol ?? "?",
        size: value,
        change: h.priceChange24h,
        isOther: false,
        pctOfPortfolio: pct,
      });
    }
    main.sort((a, b) => b.size - a.size);
    if (otherTotal > 0) {
      main.push({
        name: "Other",
        size: otherTotal,
        change: null,
        isOther: true,
        pctOfPortfolio: (otherTotal / total) * 100,
      });
    }
    return main;
  }, [holdings]);

  if (cells.length === 0) return null;

  return (
    <div
      className="h-72"
      role="img"
      aria-label={`Holdings treemap sized by USD value: ${cells
        .map((c) => `${c.name} ${c.pctOfPortfolio.toFixed(0)}%`)
        .join(", ")}`}
    >
      <ResponsiveContainer width="100%" height="100%">
        <Treemap data={cells} dataKey="size" aspectRatio={4 / 3} content={<TreemapCell />} isAnimationActive={false}>
          <Tooltip content={<TreemapTooltip />} />
        </Treemap>
      </ResponsiveContainer>
    </div>
  );
}
