"use client";

import { useCandles } from "@/lib/query/hooks";
import { Sparkline } from "@/components/charts/sparkline";
import { Skeleton } from "@/components/ui/skeleton";
import { useInView } from "@/lib/hooks/use-in-view";

const WIDTH = "w-24";
const HEIGHT = 32;

/**
 * Deferred until the row is near the viewport. Eagerly fetching one candle
 * series per row means 20 parallel requests the moment the table mounts —
 * fine against the local cache, 20 seconds of queueing against Birdeye's
 * 1 req/s free tier.
 */
export function RowSparkline({ mint }: { mint: string }) {
  const { ref, inView } = useInView<HTMLDivElement>();
  const { data, isLoading } = useCandles(mint, "1h", 24, { enabled: inView });

  const closes = data?.data.map((c) => Number(c.close)) ?? [];
  const hasSeries = closes.length >= 2;

  return (
    <div ref={ref} className={WIDTH} style={{ height: HEIGHT }}>
      {hasSeries ? (
        <Sparkline
          data={closes}
          positive={closes[closes.length - 1] >= closes[0]}
          className="w-full"
          height={HEIGHT}
        />
      ) : isLoading || !inView ? (
        <Skeleton className="h-full w-full" />
      ) : null}
    </div>
  );
}
