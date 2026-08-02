"use client";

import { useMemo, useState } from "react";
import { format } from "date-fns";
import { sequentialStep } from "@/lib/charts/colors";
import { formatCompact } from "@/lib/format";
import type { DailyActivityBucket } from "@/lib/api/types";

interface Cell {
  date: string;
  trades: number;
  buys: number;
  sells: number;
  volumeUsd: string;
  weekday: number;
}

const WEEKDAY_LABELS = ["", "Mon", "", "Wed", "", "Fri", ""];

export function ActivityHeatmap({ daily }: { daily: DailyActivityBucket[] }) {
  const [hovered, setHovered] = useState<Cell | null>(null);

  const { weeks, maxTrades, monthLabels } = useMemo(() => {
    const cells: Cell[] = daily.map((d) => {
      const dt = new Date(`${d.day}T00:00:00Z`);
      return {
        date: d.day,
        trades: d.trades,
        buys: d.buys,
        sells: d.sells,
        volumeUsd: d.volume_usd,
        weekday: dt.getUTCDay(),
      };
    });

    const first = cells[0];
    const leadingBlanks = first ? first.weekday : 0;
    const padded: (Cell | null)[] = [...Array(leadingBlanks).fill(null), ...cells];

    const weeks: (Cell | null)[][] = [];
    for (let i = 0; i < padded.length; i += 7) {
      weeks.push(padded.slice(i, i + 7));
    }

    const max = Math.max(1, ...cells.map((c) => c.trades));

    const monthLabels: { weekIndex: number; label: string }[] = [];
    let lastMonth = "";
    weeks.forEach((week, i) => {
      const firstReal = week.find((c) => c !== null);
      if (!firstReal) return;
      const month = format(new Date(`${firstReal.date}T00:00:00Z`), "MMM");
      if (month !== lastMonth) {
        monthLabels.push({ weekIndex: i, label: month });
        lastMonth = month;
      }
    });

    return { weeks, maxTrades: max, monthLabels };
  }, [daily]);

  if (daily.every((d) => d.trades === 0)) {
    return <p className="py-8 text-center text-sm text-muted-foreground">No trading activity in the last {daily.length} days.</p>;
  }

  return (
    <div>
      <div className="overflow-x-auto pb-2">
        <div className="inline-flex flex-col gap-1">
          <div className="flex gap-[3px] pl-6 text-[10px] text-muted-foreground" style={{ height: 14 }}>
            {weeks.map((_, i) => {
              const label = monthLabels.find((m) => m.weekIndex === i);
              return (
                <span key={i} className="w-[13px]">
                  {label?.label}
                </span>
              );
            })}
          </div>
          <div className="flex gap-[3px]">
            <div className="flex flex-col gap-[3px] pr-1 text-[10px] text-muted-foreground">
              {WEEKDAY_LABELS.map((l, i) => (
                <span key={i} className="flex h-[13px] items-center">
                  {l}
                </span>
              ))}
            </div>
            {weeks.map((week, wi) => (
              <div key={wi} className="flex flex-col gap-[3px]">
                {week.map((cell, di) =>
                  cell ? (
                    <button
                      key={di}
                      type="button"
                      onMouseEnter={() => setHovered(cell)}
                      onMouseLeave={() => setHovered(null)}
                      onFocus={() => setHovered(cell)}
                      onBlur={() => setHovered(null)}
                      aria-label={`${cell.date}: ${cell.trades} trades`}
                      className="size-[13px] rounded-[2px]"
                      style={{
                        backgroundColor: cell.trades === 0 ? "var(--chart-grid)" : sequentialStep(cell.trades / maxTrades),
                      }}
                    />
                  ) : (
                    <span key={di} className="size-[13px]" />
                  ),
                )}
              </div>
            ))}
          </div>
        </div>
      </div>
      <div className="flex h-8 items-center text-xs text-muted-foreground">
        {hovered ? (
          <span>
            <span className="font-medium text-foreground">{format(new Date(`${hovered.date}T00:00:00Z`), "MMM d, yyyy")}</span>
            {" · "}
            {hovered.trades} trades ({hovered.buys} buy / {hovered.sells} sell) · {formatCompact(hovered.volumeUsd)} volume
          </span>
        ) : (
          <span>Hover a day for detail</span>
        )}
      </div>
    </div>
  );
}
