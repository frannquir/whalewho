"use client";

import { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowDown, ArrowUp, ArrowUpDown } from "lucide-react";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Skeleton } from "@/components/ui/skeleton";
import { TokenIdentity } from "@/components/data/token-identity";
import { PriceChange } from "@/components/data/price-change";
import { EmptyState, ErrorState } from "@/components/data/error-state";
import { FreshnessBadge } from "@/components/data/freshness-badge";
import { UpdatedAgo } from "@/components/data/updated-ago";
import { RowSparkline } from "@/components/trending/row-sparkline";
import { useTrending } from "@/lib/query/hooks";
import { formatUsd } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { TokenSummary } from "@/lib/api/types";

type SortKey = "rank" | "price_usd" | "price_change_24h" | "volume_24h_usd" | "market_cap_usd";

const COLUMNS: { key: SortKey; label: string; align?: "right" }[] = [
  { key: "rank", label: "Token" },
  { key: "price_usd", label: "Price", align: "right" },
  { key: "price_change_24h", label: "24h", align: "right" },
  { key: "volume_24h_usd", label: "Volume", align: "right" },
  { key: "market_cap_usd", label: "Market cap", align: "right" },
];

function toNumber(v: string | number | null | undefined): number {
  if (v === null || v === undefined) return Number.NEGATIVE_INFINITY;
  return Number(v);
}

export function TrendingTable({ limit = 20 }: { limit?: number }) {
  const { data, isLoading, isError, error, refetch } = useTrending(limit);
  const router = useRouter();
  const [sortKey, setSortKey] = useState<SortKey>("rank");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("asc");

  const rows = useMemo(() => {
    const items = data?.data ?? [];
    const sorted = [...items].sort((a, b) => {
      const av = toNumber(a[sortKey]);
      const bv = toNumber(b[sortKey]);
      return sortDir === "asc" ? av - bv : bv - av;
    });
    return sorted;
  }, [data, sortKey, sortDir]);

  function toggleSort(key: SortKey) {
    if (key === sortKey) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortKey(key);
      setSortDir(key === "rank" ? "asc" : "desc");
    }
  }

  if (isError) {
    return (
      <ErrorState
        title="Couldn't load trending tokens"
        detail={error instanceof Error ? error.message : undefined}
        onRetry={() => refetch()}
      />
    );
  }

  if (!isLoading && rows.length === 0) {
    return (
      <EmptyState
        title="No trending tokens right now"
        detail="The backend hasn't cached any tokens yet. Try again shortly."
      />
    );
  }

  return (
    <div className="rounded-lg border">
      <div className="flex items-center justify-between gap-2 border-b px-4 py-2.5">
        <h2 className="text-sm font-medium">Trending tokens</h2>
        {data && <UpdatedAgo fetchedAt={data.meta.fetched_at} />}
      </div>
      {data && data.meta.source === "snapshot" && (
        <div className="px-4 pt-2.5">
          <FreshnessBadge meta={data.meta} />
        </div>
      )}
      <div className="overflow-x-auto">
        <Table>
          <TableHeader>
            <TableRow>
              {COLUMNS.map((col) => (
                <TableHead key={col.key} className={col.align === "right" ? "text-right" : undefined}>
                  <button
                    type="button"
                    onClick={() => toggleSort(col.key)}
                    className={cn(
                      "inline-flex items-center gap-1 hover:text-foreground",
                      col.align === "right" && "flex-row-reverse",
                    )}
                  >
                    {col.label}
                    {sortKey === col.key ? (
                      sortDir === "asc" ? (
                        <ArrowUp className="size-3" aria-hidden="true" />
                      ) : (
                        <ArrowDown className="size-3" aria-hidden="true" />
                      )
                    ) : (
                      <ArrowUpDown className="size-3 opacity-30" aria-hidden="true" />
                    )}
                  </button>
                </TableHead>
              ))}
              <TableHead className="text-right">24h trend</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {isLoading &&
              Array.from({ length: 10 }).map((_, i) => (
                <TableRow key={i}>
                  <TableCell>
                    <div className="flex items-center gap-2.5">
                      <Skeleton className="size-6 shrink-0 rounded-full" />
                      <div className="space-y-1">
                        <Skeleton className="h-3.5 w-16" />
                        <Skeleton className="h-2.5 w-24" />
                      </div>
                    </div>
                  </TableCell>
                  <TableCell>
                    <Skeleton className="ml-auto h-4 w-20" />
                  </TableCell>
                  <TableCell>
                    <Skeleton className="ml-auto h-4 w-16" />
                  </TableCell>
                  <TableCell>
                    <Skeleton className="ml-auto h-4 w-16" />
                  </TableCell>
                  <TableCell>
                    <Skeleton className="ml-auto h-4 w-16" />
                  </TableCell>
                  <TableCell>
                    <Skeleton className="ml-auto h-8 w-24" />
                  </TableCell>
                </TableRow>
              ))}
            {!isLoading &&
              rows.map((token: TokenSummary) => (
                <TableRow
                  key={token.mint}
                  tabIndex={0}
                  role="link"
                  aria-label={`Open ${token.symbol ?? token.mint}`}
                  className="cursor-pointer focus-visible:bg-muted/50 focus-visible:outline-none"
                  onClick={() => router.push(`/token/${token.mint}`)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") router.push(`/token/${token.mint}`);
                  }}
                >
                  <TableCell>
                    <TokenIdentity logoUri={token.logo_uri} symbol={token.symbol} name={token.name} />
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{formatUsd(token.price_usd)}</TableCell>
                  <TableCell className="text-right">
                    <PriceChange value={token.price_change_24h} className="justify-end" />
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {formatUsd(token.volume_24h_usd, { compact: true })}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {formatUsd(token.market_cap_usd, { compact: true })}
                  </TableCell>
                  <TableCell className="text-right">
                    <div className="flex justify-end">
                      <RowSparkline mint={token.mint} />
                    </div>
                  </TableCell>
                </TableRow>
              ))}
          </TableBody>
        </Table>
      </div>
    </div>
  );
}
