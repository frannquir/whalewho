"use client";

import { CircleCheck, CircleOff, CircleDot } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Skeleton } from "@/components/ui/skeleton";
import { ErrorState } from "@/components/data/error-state";
import { ProviderChain } from "@/components/architecture/provider-chain";
import { useProvidersPanel } from "@/lib/query/hooks";
import { relativeTime } from "@/lib/format";
import type { CircuitState } from "@/lib/api/types";

const CIRCUIT_STYLE: Record<CircuitState, { icon: typeof CircleCheck; color: string; label: string }> = {
  closed: { icon: CircleCheck, color: "var(--status-good)", label: "Closed" },
  half_open: { icon: CircleDot, color: "var(--status-warning)", label: "Half-open" },
  open: { icon: CircleOff, color: "var(--status-critical)", label: "Open" },
};

export function ProvidersPanel() {
  const { data, isLoading, isError, error, refetch } = useProvidersPanel();

  if (isError) {
    return (
      <ErrorState
        title="Couldn't reach /meta/providers"
        detail={error instanceof Error ? error.message : undefined}
        onRetry={() => refetch()}
      />
    );
  }

  if (isLoading || !data) {
    return <Skeleton className="h-72 w-full" />;
  }

  return (
    <div className="flex flex-col gap-5">
      <div className="flex items-center gap-2 text-sm">
        <span className="text-muted-foreground">Demo mode</span>
        <Badge variant={data.demo_mode ? "outline" : "default"}>
          {data.demo_mode ? "on — live providers bypassed" : "off"}
        </Badge>
      </div>

      <div className="overflow-x-auto rounded-lg border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Provider</TableHead>
              <TableHead>Circuit</TableHead>
              <TableHead className="text-right">Calls</TableHead>
              <TableHead className="text-right">Failed</TableHead>
              <TableHead className="text-right">Cache hits</TableHead>
              <TableHead>Last error</TableHead>
              <TableHead className="text-right">Last success</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {data.providers.map((p) => {
              const circuit = CIRCUIT_STYLE[p.circuit_state];
              const Icon = circuit.icon;
              return (
                <TableRow key={p.name}>
                  <TableCell>
                    <div className="font-medium capitalize">{p.name}</div>
                    {!p.enabled && (
                      <div className="text-xs text-muted-foreground">{p.disabled_reason}</div>
                    )}
                  </TableCell>
                  <TableCell>
                    <span className="inline-flex items-center gap-1.5" style={{ color: circuit.color }}>
                      <Icon className="size-3.5" aria-hidden="true" />
                      {circuit.label}
                    </span>
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{p.calls_made.toLocaleString()}</TableCell>
                  <TableCell className="text-right tabular-nums">{p.calls_failed.toLocaleString()}</TableCell>
                  <TableCell className="text-right tabular-nums">{p.cache_hits.toLocaleString()}</TableCell>
                  <TableCell className="max-w-48 truncate text-xs text-muted-foreground">
                    {p.last_error ?? "—"}
                  </TableCell>
                  <TableCell className="text-right text-xs text-muted-foreground">
                    {p.last_success_at ? relativeTime(p.last_success_at) : "—"}
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </div>

      <div>
        <h3 className="mb-2 text-sm font-medium">Routing table</h3>
        <ProviderChain routing={data.routing} />
      </div>
    </div>
  );
}
