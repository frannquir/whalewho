"use client";

import { useMemo } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { ErrorState } from "@/components/data/error-state";
import { ApiError } from "@/lib/api/client";
import {
  useWalletHoldings,
  useWalletStats,
  useWalletSummary,
  useWalletTrades,
} from "@/lib/query/hooks";
import { useHoldingsWithChange } from "@/lib/query/hooks/holdings-with-change";
import { WalletHeader } from "@/components/wallet/wallet-header";
import { HoldingsTreemap } from "@/components/wallet/holdings-treemap";
import { HoldingsTable } from "@/components/wallet/holdings-table";
import { ActivityHeatmap } from "@/components/wallet/activity-heatmap";
import { BuySellDonut } from "@/components/wallet/buy-sell-donut";
import { TopTokensBar } from "@/components/wallet/top-tokens-bar";
import { WalletTradesTable } from "@/components/wallet/wallet-trades-table";
import {
  HeatmapSkeleton,
  TreemapSkeleton,
  WalletPageSkeleton,
} from "@/components/wallet/wallet-page-skeleton";
import { TableSkeleton } from "@/components/token/token-page-skeleton";
import { Breadcrumbs } from "@/components/nav/breadcrumbs";
import { useRecordRecentlyViewed } from "@/lib/hooks/use-recently-viewed";
import { truncateAddress } from "@/lib/format";

export function WalletPageClient({ address }: { address: string }) {
  const summary = useWalletSummary(address);
  const holdings = useWalletHoldings(address);
  const stats = useWalletStats(address, 90);
  const trades = useWalletTrades(address, 50);

  const holdingsWithChange = useHoldingsWithChange(holdings.data?.data ?? []);
  const allTrades = useMemo(() => trades.data?.pages.flatMap((p) => p.data.items) ?? [], [trades.data]);

  // Before the early returns — hook order has to stay stable across renders.
  useRecordRecentlyViewed(
    summary.data ? { kind: "wallet", address, label: truncateAddress(address, 4) } : null,
  );

  if (summary.isLoading) return <WalletPageSkeleton />;

  if (summary.isError) {
    const invalid = summary.error instanceof ApiError && summary.error.status === 422;
    return (
      <ErrorState
        title={invalid ? "Not a valid Solana address" : "Couldn't load this wallet"}
        detail={
          invalid
            ? "Addresses are base58, 32–44 characters, decoding to 32 bytes."
            : summary.error instanceof Error
              ? summary.error.message
              : undefined
        }
        onRetry={invalid ? undefined : () => summary.refetch()}
        className="mt-6"
      />
    );
  }

  if (!summary.data) return null;

  return (
    <div className="flex flex-col gap-6">
      <Breadcrumbs
        trail={[{ label: "Trending", href: "/" }, { label: `Wallet ${truncateAddress(address, 4)}` }]}
      />
      <WalletHeader envelope={summary.data} />

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Holdings</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          {holdings.isLoading && (
            <>
              <TreemapSkeleton />
              <TableSkeleton rows={5} cols={5} />
            </>
          )}
          {holdings.isError && (
            <ErrorState
              title="Couldn't load holdings"
              detail={holdings.error instanceof Error ? holdings.error.message : undefined}
              onRetry={() => holdings.refetch()}
            />
          )}
          {holdings.data && (
            <>
              <HoldingsTreemap holdings={holdingsWithChange} />
              <HoldingsTable holdings={holdings.data.data} />
            </>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Trading activity (90 days)</CardTitle>
        </CardHeader>
        <CardContent>
          {stats.isLoading && <HeatmapSkeleton />}
          {stats.isError && (
            <ErrorState
              title="Couldn't load activity stats"
              detail={stats.error instanceof Error ? stats.error.message : undefined}
              onRetry={() => stats.refetch()}
            />
          )}
          {stats.data && <ActivityHeatmap daily={stats.data.data.daily_activity} />}
        </CardContent>
      </Card>

      <div className="grid gap-4 sm:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Buy / sell split</CardTitle>
          </CardHeader>
          <CardContent>
            {stats.isLoading && <Skeleton className="h-48 w-full" />}
            {stats.data && (
              <BuySellDonut buyCount={stats.data.data.buy_count} sellCount={stats.data.data.sell_count} />
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Most-traded tokens</CardTitle>
          </CardHeader>
          <CardContent>
            {trades.isLoading ? <Skeleton className="h-48 w-full" /> : <TopTokensBar trades={allTrades} />}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Trade history</CardTitle>
        </CardHeader>
        <CardContent>
          <WalletTradesTable address={address} />
        </CardContent>
      </Card>
    </div>
  );
}
