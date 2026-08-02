import { TrendingDown, TrendingUp } from "lucide-react";
import { cn } from "@/lib/utils";
import { formatPercent } from "@/lib/format";

/**
 * Signed 24h-style percent change. Color never carries the meaning alone —
 * green/red fails CVD separation as a bare pair (see lib/charts/colors.ts),
 * so an up/down icon always rides alongside the text.
 */
export function PriceChange({
  value,
  className,
  iconClassName,
}: {
  value: string | number | null | undefined;
  className?: string;
  iconClassName?: string;
}) {
  if (value === null || value === undefined) {
    return <span className={cn("text-muted-foreground", className)}>—</span>;
  }
  const n = Number(value);
  const isUp = n > 0;
  const isDown = n < 0;
  const Icon = isDown ? TrendingDown : TrendingUp;

  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 font-medium tabular-nums",
        isUp && "text-[var(--status-good)]",
        isDown && "text-[var(--status-critical)]",
        !isUp && !isDown && "text-muted-foreground",
        className,
      )}
    >
      {(isUp || isDown) && <Icon className={cn("size-3.5", iconClassName)} aria-hidden="true" />}
      {formatPercent(value)}
    </span>
  );
}
