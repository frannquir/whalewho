"use client";

import { useEffect, useState } from "react";
import { relativeTime } from "@/lib/format";
import { cn } from "@/lib/utils";

/** Live-ticking "updated 14s ago" label, driven by `meta.fetched_at`. */
export function UpdatedAgo({ fetchedAt, className }: { fetchedAt: string; className?: string }) {
  const [, setTick] = useState(0);

  useEffect(() => {
    const id = setInterval(() => setTick((n) => n + 1), 5_000);
    return () => clearInterval(id);
  }, []);

  return (
    <span className={cn("text-xs text-muted-foreground", className)}>
      updated {relativeTime(fetchedAt)}
    </span>
  );
}
