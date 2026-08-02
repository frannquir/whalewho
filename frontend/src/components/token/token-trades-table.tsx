"use client";

import { ExternalLink, Loader2 } from "lucide-react";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Skeleton } from "@/components/ui/skeleton";
import { SideBadge } from "@/components/data/side-badge";
import { EmptyState, ErrorState } from "@/components/data/error-state";
import { useTokenTrades } from "@/lib/query/hooks";
import { formatAmount, formatUsd, relativeTime, truncateAddress } from "@/lib/format";
import { useInfiniteScrollSentinel } from "@/lib/hooks/use-infinite-scroll-sentinel";

export function TokenTradesTable({ mint }: { mint: string }) {
  const {
    data,
    isLoading,
    isError,
    error,
    refetch,
    fetchNextPage,
    hasNextPage,
    isFetchingNextPage,
  } = useTokenTrades(mint, 50);

  const sentinelRef = useInfiniteScrollSentinel(() => fetchNextPage(), Boolean(hasNextPage) && !isFetchingNextPage);

  if (isError) {
    return (
      <ErrorState
        title="Couldn't load recent trades"
        detail={error instanceof Error ? error.message : undefined}
        onRetry={() => refetch()}
      />
    );
  }

  const trades = data?.pages.flatMap((p) => p.data.items) ?? [];

  if (isLoading) {
    return (
      <div className="space-y-2">
        {Array.from({ length: 6 }).map((_, i) => (
          <Skeleton key={i} className="h-10 w-full" />
        ))}
      </div>
    );
  }

  if (trades.length === 0) {
    return (
      <EmptyState
        title="No trades recorded for this token yet"
        detail="Trades are indexed from wallet lookups, so a token nobody has queried yet starts empty."
      />
    );
  }

  return (
    <div className="rounded-lg border">
      <div className="max-h-96 overflow-y-auto">
        <Table>
          <TableHeader className="sticky top-0 bg-background">
            <TableRow>
              <TableHead>Side</TableHead>
              <TableHead className="text-right">Amount</TableHead>
              <TableHead className="text-right">USD value</TableHead>
              <TableHead className="text-right">Tx</TableHead>
              <TableHead className="text-right">Time</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {trades.map((t) => (
              <TableRow key={t.signature}>
                <TableCell>
                  <SideBadge side={t.side} />
                </TableCell>
                <TableCell className="text-right tabular-nums">
                  {formatAmount(t.amount)} {t.symbol ?? ""}
                </TableCell>
                <TableCell className="text-right tabular-nums">{formatUsd(t.usd_value)}</TableCell>
                <TableCell className="text-right">
                  <a
                    href={`https://solscan.io/tx/${t.signature}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 font-mono text-xs text-[var(--series-1)] hover:underline"
                  >
                    {truncateAddress(t.signature, 4)}
                    <ExternalLink className="size-3" aria-hidden="true" />
                  </a>
                </TableCell>
                <TableCell className="text-right text-xs text-muted-foreground">
                  {relativeTime(t.block_time)}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        <div ref={sentinelRef} className="flex justify-center py-3">
          {isFetchingNextPage && <Loader2 className="size-4 animate-spin text-muted-foreground" aria-hidden="true" />}
        </div>
      </div>
    </div>
  );
}
