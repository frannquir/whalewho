"use client";

import { useMemo } from "react";
import { Bar, BarChart, Cell, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { CHART_INK, sequentialStep } from "@/lib/charts/colors";
import { EmptyState } from "@/components/data/error-state";
import type { Trade } from "@/lib/api/types";

export function TopTokensBar({ trades }: { trades: Trade[] }) {
  const data = useMemo(() => {
    const counts = new Map<string, { symbol: string; count: number }>();
    for (const t of trades) {
      const key = t.mint;
      const entry = counts.get(key) ?? { symbol: t.symbol ?? key.slice(0, 4), count: 0 };
      entry.count += 1;
      counts.set(key, entry);
    }
    return [...counts.values()]
      .sort((a, b) => b.count - a.count)
      .slice(0, 5)
      .reverse();
  }, [trades]);

  if (data.length === 0) {
    return <EmptyState title="No trades yet" className="h-full" />;
  }

  const max = Math.max(...data.map((d) => d.count));

  return (
    <div className="h-48">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} layout="vertical" margin={{ top: 4, right: 20, left: 4, bottom: 0 }}>
          <XAxis type="number" hide domain={[0, "auto"]} />
          <YAxis
            type="category"
            dataKey="symbol"
            width={72}
            tick={{ fill: CHART_INK.secondary, fontSize: 12 }}
            axisLine={false}
            tickLine={false}
          />
          <Tooltip
            cursor={{ fill: "var(--chart-grid)", opacity: 0.4 }}
            formatter={(value) => [`${Number(value ?? 0)} trades`, ""]}
            contentStyle={{
              background: "var(--popover)",
              border: "1px solid var(--border)",
              borderRadius: 8,
              fontSize: 12,
            }}
          />
          <Bar dataKey="count" radius={[0, 3, 3, 0]} isAnimationActive={false} barSize={18}>
            {data.map((d) => (
              <Cell key={d.symbol} fill={sequentialStep(0.4 + 0.6 * (d.count / max))} />
            ))}
            <LabelList dataKey="count" position="right" fill={CHART_INK.secondary} fontSize={11} />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
