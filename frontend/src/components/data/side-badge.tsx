import { ArrowDownLeft, ArrowUpRight } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import type { TradeSide } from "@/lib/api/types";

export function SideBadge({ side }: { side: TradeSide }) {
  const isBuy = side === "buy";
  const Icon = isBuy ? ArrowUpRight : ArrowDownLeft;
  return (
    <Badge
      variant="outline"
      className="gap-1 border-transparent font-medium"
      style={{
        backgroundColor: isBuy ? "color-mix(in oklch, var(--status-good) 15%, transparent)" : "color-mix(in oklch, var(--status-critical) 15%, transparent)",
        color: isBuy ? "var(--status-good)" : "var(--status-critical)",
      }}
    >
      <Icon className="size-3" aria-hidden="true" />
      {isBuy ? "Buy" : "Sell"}
    </Badge>
  );
}
