"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ErrorState, NotFoundState } from "@/components/data/error-state";
import { ApiError } from "@/lib/api/client";
import { useCandles, useTokenOverview, useTokenTrades } from "@/lib/query/hooks";
import { TokenHeader } from "@/components/token/token-header";
import { TokenStatGrid } from "@/components/token/token-stat-grid";
import { CandlestickChart } from "@/components/charts/candlestick-chart";
import { IntervalToggle } from "@/components/token/interval-toggle";
import { BuySellPressure } from "@/components/token/buy-sell-pressure";
import { TokenTradesTable } from "@/components/token/token-trades-table";
import { ChartSkeleton, TokenPageSkeleton } from "@/components/token/token-page-skeleton";
import { Skeleton } from "@/components/ui/skeleton";
import { Breadcrumbs } from "@/components/nav/breadcrumbs";
import { useRecordRecentlyViewed } from "@/lib/hooks/use-recently-viewed";
import { truncateAddress } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { Interval } from "@/lib/api/types";

const INTERVAL_LIMIT: Record<Interval, number> = {
  "1m": 180,
  "5m": 288,
  "15m": 192,
  "1h": 168,
  "4h": 180,
  "1d": 180,
};

export function TokenPageClient({ mint }: { mint: string }) {
  const [interval, setInterval] = useState<Interval>("1h");
  const overview = useTokenOverview(mint);
  const candles = useCandles(mint, interval, INTERVAL_LIMIT[interval]);
  const trades = useTokenTrades(mint, 50);

  const allTrades = useMemo(
    () => trades.data?.pages.flatMap((p) => p.data.items) ?? [],
    [trades.data],
  );

  const token = overview.data?.data;
  // Before the early returns — hook order has to stay stable across renders.
  useRecordRecentlyViewed(
    token ? { kind: "token", address: mint, label: token.symbol ?? truncateAddress(mint, 4) } : null,
  );

  if (overview.isLoading) return <TokenPageSkeleton />;

  if (overview.isError) {
    if (overview.error instanceof ApiError && overview.error.isNotFound) {
      return (
        <NotFoundState
          title="No provider recognizes this mint"
          detail="Every configured provider agrees this address isn't a known token."
          className="mt-6"
        >
          <p className="mt-4 text-sm text-muted-foreground">
            Looking for a wallet instead?{" "}
            <Link href={`/wallet/${mint}`} className="font-medium text-[var(--series-1)] hover:underline">
              Try {truncateAddress(mint, 6)} as a wallet address
            </Link>
          </p>
        </NotFoundState>
      );
    }
    return (
      <ErrorState
        title="Couldn't load this token"
        detail={overview.error instanceof Error ? overview.error.message : undefined}
        onRetry={() => overview.refetch()}
        className="mt-6"
      />
    );
  }

  if (!overview.data) return null;

  return (
    <div className="flex flex-col gap-6">
      <Breadcrumbs
        trail={[
          { label: "Trending", href: "/" },
          { label: overview.data.data.symbol ?? truncateAddress(mint, 4) },
        ]}
      />
      <TokenHeader envelope={overview.data} />
      <TokenStatGrid token={overview.data.data} />

      <Card>
        <CardHeader className="flex-row items-center justify-between space-y-0">
          <CardTitle className="text-base">Price</CardTitle>
          <IntervalToggle value={interval} onChange={setInterval} />
        </CardHeader>
        <CardContent>
          {candles.isLoading && <ChartSkeleton />}
          {candles.isError && (
            <ErrorState
              title="Couldn't load candle data"
              detail={candles.error instanceof Error ? candles.error.message : undefined}
              onRetry={() => candles.refetch()}
            />
          )}
          {candles.data && candles.data.data.length === 0 && (
            <p className="py-10 text-center text-sm text-muted-foreground">
              No candle data available for this interval yet.
            </p>
          )}
          {candles.data && candles.data.data.length > 0 && (
            <div
              className={cn(
                "transition-opacity duration-200",
                candles.isFetching && "opacity-60",
              )}
              aria-busy={candles.isFetching}
            >
              <CandlestickChart candles={candles.data.data} interval={interval} />
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Buy vs. sell pressure</CardTitle>
        </CardHeader>
        <CardContent>
          {trades.isLoading ? (
            <div>
              <Skeleton className="mb-3 h-2.5 w-full rounded-full" />
              <Skeleton className="h-56 w-full" />
            </div>
          ) : (
            <BuySellPressure trades={allTrades} />
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Recent trades</CardTitle>
        </CardHeader>
        <CardContent>
          <TokenTradesTable mint={mint} />
        </CardContent>
      </Card>
    </div>
  );
}
