"use client";

import { useCandles } from "@/lib/query/hooks";
import { Sparkline } from "@/components/charts/sparkline";
import { Skeleton } from "@/components/ui/skeleton";

export function RowSparkline({ mint }: { mint: string }) {
  const { data, isLoading } = useCandles(mint, "1h", 24);

  if (isLoading) return <Skeleton className="h-8 w-24" />;

  const closes = data?.data.map((c) => Number(c.close)) ?? [];
  if (closes.length < 2) return <div className="h-8 w-24" aria-hidden="true" />;

  const positive = closes[closes.length - 1] >= closes[0];
  return <Sparkline data={closes} positive={positive} className="w-24" height={32} />;
}
