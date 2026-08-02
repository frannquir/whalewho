import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { TableSkeleton } from "@/components/token/token-page-skeleton";

function TileSkeleton() {
  return (
    <Card className="gap-0 py-4">
      <CardContent className="px-4">
        <Skeleton className="h-4 w-20" />
        <Skeleton className="mt-2 h-7 w-28" />
      </CardContent>
    </Card>
  );
}

/** Matches WalletPageClient box for box so real content fills in without reflow. */
export function WalletPageSkeleton() {
  return (
    <div className="flex flex-col gap-6" aria-busy="true" aria-label="Loading wallet">
      <div className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Skeleton className="h-6 w-40" />
            <Skeleton className="size-7 rounded-md" />
            <Skeleton className="h-3 w-16" />
          </div>
          <Skeleton className="h-4 w-28" />
        </div>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
          {Array.from({ length: 3 }).map((_, i) => (
            <TileSkeleton key={i} />
          ))}
        </div>
      </div>

      <Card>
        <CardHeader>
          <Skeleton className="h-5 w-24" />
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <TreemapSkeleton />
          <TableSkeleton rows={5} cols={5} />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <Skeleton className="h-5 w-48" />
        </CardHeader>
        <CardContent>
          <HeatmapSkeleton />
        </CardContent>
      </Card>

      <div className="grid gap-4 sm:grid-cols-2">
        {Array.from({ length: 2 }).map((_, i) => (
          <Card key={i}>
            <CardHeader>
              <Skeleton className="h-5 w-32" />
            </CardHeader>
            <CardContent>
              <Skeleton className="h-48 w-full" />
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  );
}

/** Nested rectangles in the treemap's real proportions, not one grey block. */
export function TreemapSkeleton() {
  return (
    <div className="flex h-72 gap-0.5">
      <div className="flex flex-[3] flex-col gap-0.5">
        <Skeleton className="flex-[2] rounded-sm" />
        <Skeleton className="flex-1 rounded-sm" />
      </div>
      <div className="flex flex-[2] flex-col gap-0.5">
        <Skeleton className="flex-1 rounded-sm" />
        <Skeleton className="flex-1 rounded-sm" />
        <div className="flex flex-1 gap-0.5">
          <Skeleton className="flex-1 rounded-sm" />
          <Skeleton className="flex-1 rounded-sm" />
        </div>
      </div>
    </div>
  );
}

/** The contributions-calendar grid at its real cell size. */
export function HeatmapSkeleton() {
  return (
    <div className="flex flex-col gap-1">
      <div className="flex gap-[3px] pl-6">
        {Array.from({ length: 14 }).map((_, i) => (
          <Skeleton key={i} className="h-2.5 w-[13px]" />
        ))}
      </div>
      <div className="flex gap-[3px]">
        <div className="flex w-6 flex-col gap-[3px]">
          {Array.from({ length: 7 }).map((_, i) => (
            <Skeleton key={i} className="h-[13px] w-4" />
          ))}
        </div>
        {Array.from({ length: 14 }).map((_, w) => (
          <div key={w} className="flex flex-col gap-[3px]">
            {Array.from({ length: 7 }).map((_, d) => (
              <Skeleton key={d} className="size-[13px] rounded-[2px]" />
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}
