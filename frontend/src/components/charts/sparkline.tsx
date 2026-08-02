"use client";

import { Area, AreaChart, ResponsiveContainer, YAxis } from "recharts";
import { STATUS } from "@/lib/charts/colors";

/**
 * A trend indicator, not a chart in its own right — no axes, no tooltip, no
 * legend. Color still never carries meaning alone: it always sits beside the
 * numeric delta it illustrates (see PriceChange).
 */
export function Sparkline({
  data,
  positive,
  className,
  height = 32,
}: {
  data: number[];
  positive: boolean;
  className?: string;
  height?: number;
}) {
  if (data.length < 2) {
    return <div className={className} style={{ height }} aria-hidden="true" />;
  }
  const points = data.map((v, i) => ({ i, v }));
  const color = positive ? STATUS.good : STATUS.critical;
  const domainPad = (Math.max(...data) - Math.min(...data)) * 0.1 || 1;

  return (
    <div className={className} style={{ height }} aria-hidden="true">
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={points} margin={{ top: 2, right: 2, bottom: 2, left: 2 }}>
          <YAxis
            hide
            domain={[Math.min(...data) - domainPad, Math.max(...data) + domainPad]}
          />
          <defs>
            <linearGradient id={`spark-${positive ? "up" : "down"}`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={color} stopOpacity={0.25} />
              <stop offset="100%" stopColor={color} stopOpacity={0} />
            </linearGradient>
          </defs>
          <Area
            type="monotone"
            dataKey="v"
            stroke={color}
            strokeWidth={1.5}
            fill={`url(#spark-${positive ? "up" : "down"})`}
            isAnimationActive={false}
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}
