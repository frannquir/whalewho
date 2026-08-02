import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

function StatSkeleton() {
  return (
    <div className="rounded-lg border border-border p-3">
      <Skeleton className="h-3 w-16" />
      <Skeleton className="mt-2 h-5 w-24" />
    </div>
  );
}

/**
 * Mirrors TokenPageClient's layout box for box — same card count, same grid
 * columns, same heights — so the transition to real content is a fill, not a
 * reflow.
 */
export function TokenPageSkeleton() {
  return (
    <div className="flex flex-col gap-6" aria-busy="true" aria-label="Loading token">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-center gap-3">
          <Skeleton className="size-10 rounded-full" />
          <div className="space-y-1.5">
            <Skeleton className="h-4 w-20" />
            <Skeleton className="h-3 w-28" />
          </div>
          <Skeleton className="hidden h-3 w-24 sm:block" />
        </div>
        <Skeleton className="h-4 w-28" />
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
        {Array.from({ length: 5 }).map((_, i) => (
          <StatSkeleton key={i} />
        ))}
      </div>

      <Card>
        <CardHeader className="flex-row items-center justify-between space-y-0">
          <Skeleton className="h-5 w-16" />
          <Skeleton className="h-7 w-40 rounded-md" />
        </CardHeader>
        <CardContent>
          <ChartSkeleton />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <Skeleton className="h-5 w-40" />
        </CardHeader>
        <CardContent>
          <Skeleton className="mb-3 h-2.5 w-full rounded-full" />
          <Skeleton className="h-56 w-full" />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <Skeleton className="h-5 w-32" />
        </CardHeader>
        <CardContent>
          <TableSkeleton rows={5} cols={5} />
        </CardContent>
      </Card>
    </div>
  );
}

/**
 * A chart placeholder that occupies the chart's real geometry — plot area,
 * y-axis gutter, x-axis strip, volume pane — rather than one grey slab. A
 * generic block collapses into the real chart with a visible jump.
 */
export function ChartSkeleton({ className }: { className?: string }) {
  return (
    <div className={className}>
      <div className="flex h-72 gap-2 sm:h-80">
        <div className="flex w-14 shrink-0 flex-col justify-between py-1">
          {Array.from({ length: 5 }).map((_, i) => (
            <Skeleton key={i} className="h-2.5 w-full" />
          ))}
        </div>
        <div className="flex flex-1 items-end gap-[3px]">
          {Array.from({ length: 40 }).map((_, i) => (
            <Skeleton
              key={i}
              className="flex-1 rounded-sm"
              // Deterministic pseudo-random heights: a flat row of equal bars
              // reads as a broken chart, and Math.random() would desync between
              // the server render and hydration.
              style={{ height: `${34 + ((i * 37) % 55)}%` }}
            />
          ))}
        </div>
      </div>
      <div className="mt-2 flex gap-2">
        <div className="w-14 shrink-0" />
        <div className="flex flex-1 items-end gap-[3px] h-16 sm:h-20">
          {Array.from({ length: 40 }).map((_, i) => (
            <Skeleton
              key={i}
              className="flex-1 rounded-sm"
              style={{ height: `${18 + ((i * 53) % 46)}%` }}
            />
          ))}
        </div>
      </div>
    </div>
  );
}

export function TableSkeleton({ rows = 6, cols = 5 }: { rows?: number; cols?: number }) {
  return (
    <div className="rounded-lg border">
      <div className="flex gap-3 border-b px-3 py-2.5">
        {Array.from({ length: cols }).map((_, i) => (
          <Skeleton key={i} className="h-3 flex-1" />
        ))}
      </div>
      {Array.from({ length: rows }).map((_, r) => (
        <div key={r} className="flex items-center gap-3 border-b px-3 py-3 last:border-0">
          {Array.from({ length: cols }).map((_, c) => (
            <Skeleton key={c} className="h-4 flex-1" />
          ))}
        </div>
      ))}
    </div>
  );
}
