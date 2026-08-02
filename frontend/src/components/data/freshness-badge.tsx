import { Database, History } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import type { Meta } from "@/lib/api/types";

/**
 * `meta.source === "snapshot"` means every live provider failed (or demo mode
 * is on) and fixtures answered instead — never hidden, per the freshness
 * contract this project demonstrates. `meta.stale` (without snapshot) means a
 * degraded/cached fallback answered rather than the preferred provider; shown
 * distinctly, one step down in urgency.
 */
export function FreshnessBadge({ meta, className }: { meta: Meta; className?: string }) {
  if (meta.source === "snapshot") {
    return (
      <Tooltip>
        <TooltipTrigger>
          <Badge
            variant="outline"
            className={`border-[var(--status-warning)]/40 bg-[var(--status-warning)]/15 text-[color-mix(in_oklch,var(--status-warning)_75%,var(--chart-ink))] ${className ?? ""}`}
          >
            <Database className="size-3" aria-hidden="true" />
            Demo data
          </Badge>
        </TooltipTrigger>
        <TooltipContent>
          {meta.degraded_from?.length
            ? `Every live provider failed (${meta.degraded_from.join(", ")}); serving committed fixtures.`
            : "Demo mode is on; serving committed fixtures."}
        </TooltipContent>
      </Tooltip>
    );
  }

  if (meta.stale) {
    return (
      <Tooltip>
        <TooltipTrigger>
          <Badge variant="outline" className={`text-muted-foreground ${className ?? ""}`}>
            <History className="size-3" aria-hidden="true" />
            Stale
          </Badge>
        </TooltipTrigger>
        <TooltipContent>
          {`Served from ${meta.source} as a degraded fallback, not the preferred provider.`}
        </TooltipContent>
      </Tooltip>
    );
  }

  return null;
}
