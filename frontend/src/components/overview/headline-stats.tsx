"use client";

import { Coins, DollarSign, Activity, Percent } from "lucide-react";
import { StatTile, StatTileSkeleton } from "@/components/data/stat-tile";
import { PriceChange } from "@/components/data/price-change";
import { ErrorState } from "@/components/data/error-state";
import { FreshnessBadge } from "@/components/data/freshness-badge";
import { UpdatedAgo } from "@/components/data/updated-ago";
import { useStatsOverview } from "@/lib/query/hooks";
import { formatUsd, formatCompact } from "@/lib/format";

export function HeadlineStats() {
  const { data, isLoading, isError, error, refetch } = useStatsOverview();

  if (isError) {
    return (
      <ErrorState
        title="Couldn't load overview stats"
        detail={error instanceof Error ? error.message : undefined}
        onRetry={() => refetch()}
      />
    );
  }

  if (isLoading || !data) {
    return (
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <StatTileSkeleton key={i} />
        ))}
      </div>
    );
  }

  const s = data.data;

  return (
    <div>
      <div className="mb-2 flex items-center justify-between gap-2">
        <FreshnessBadge meta={data.meta} />
        <UpdatedAgo fetchedAt={data.meta.fetched_at} />
      </div>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatTile
          label="Tracked tokens"
          value={s.tracked_tokens.toLocaleString()}
          icon={Coins}
        />
        <StatTile
          label="Total market cap"
          value={formatUsd(s.total_market_cap_usd, { compact: true })}
          icon={DollarSign}
        />
        <StatTile
          label="24h volume"
          value={formatUsd(s.total_volume_24h_usd, { compact: true })}
          icon={Activity}
        />
        <StatTile
          label="Avg 24h change"
          value={<PriceChange value={s.avg_price_change_24h} className="text-2xl font-semibold" />}
          icon={Percent}
        />
      </div>
      {s.trending_sample_size > 0 && (
        <p className="mt-2 text-xs text-muted-foreground">
          Market aggregates computed over the top {s.trending_sample_size} trending tokens · {formatCompact(s.trades_indexed)} trades indexed
        </p>
      )}
    </div>
  );
}
