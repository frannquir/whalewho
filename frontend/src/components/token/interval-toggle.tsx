"use client";

import { cn } from "@/lib/utils";
import type { Interval } from "@/lib/api/types";

const INTERVALS: Interval[] = ["5m", "1h", "4h", "1d"];

export function IntervalToggle({
  value,
  onChange,
}: {
  value: Interval;
  onChange: (interval: Interval) => void;
}) {
  return (
    <div role="radiogroup" aria-label="Candle interval" className="inline-flex rounded-md border border-border p-0.5">
      {INTERVALS.map((interval) => (
        <button
          key={interval}
          type="button"
          role="radio"
          aria-checked={value === interval}
          onClick={() => onChange(interval)}
          className={cn(
            "rounded px-2.5 py-1 text-xs font-medium transition-colors",
            value === interval
              ? "bg-primary text-primary-foreground"
              : "text-muted-foreground hover:text-foreground",
          )}
        >
          {interval}
        </button>
      ))}
    </div>
  );
}
