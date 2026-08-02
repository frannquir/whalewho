"use client";

import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts";
import { STATUS } from "@/lib/charts/colors";
import { EmptyState } from "@/components/data/error-state";

export function BuySellDonut({ buyCount, sellCount }: { buyCount: number; sellCount: number }) {
  const total = buyCount + sellCount;
  if (total === 0) {
    return <EmptyState title="No trades yet" className="h-full" />;
  }

  const data = [
    { name: "Buys", value: buyCount, color: STATUS.good },
    { name: "Sells", value: sellCount, color: STATUS.critical },
  ];

  return (
    <div>
      <div className="h-48">
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie
              data={data}
              dataKey="value"
              nameKey="name"
              innerRadius="60%"
              outerRadius="90%"
              paddingAngle={2}
              isAnimationActive={false}
            >
              {data.map((d) => (
                <Cell key={d.name} fill={d.color} stroke="var(--chart-surface)" strokeWidth={2} />
              ))}
            </Pie>
            <Tooltip
              formatter={(value, name) => {
                const n = Number(value ?? 0);
                return [`${n} (${((n / total) * 100).toFixed(0)}%)`, name];
              }}
              contentStyle={{
                background: "var(--popover)",
                border: "1px solid var(--border)",
                borderRadius: 8,
                fontSize: 12,
              }}
            />
          </PieChart>
        </ResponsiveContainer>
      </div>
      <div className="flex items-center justify-center gap-4 text-xs">
        <span className="inline-flex items-center gap-1.5">
          <span className="size-2.5 rounded-[2px]" style={{ backgroundColor: STATUS.good }} />
          Buys ({buyCount})
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="size-2.5 rounded-[2px]" style={{ backgroundColor: STATUS.critical }} />
          Sells ({sellCount})
        </span>
      </div>
    </div>
  );
}
