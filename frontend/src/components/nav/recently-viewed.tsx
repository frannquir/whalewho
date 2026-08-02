"use client";

import Link from "next/link";
import { Coins, History, Wallet } from "lucide-react";
import { useRecentlyViewed } from "@/lib/hooks/use-recently-viewed";

export function RecentlyViewed() {
  const { entries } = useRecentlyViewed();

  // Renders nothing until something has been visited, so a first-time reviewer
  // never sees an empty shelf.
  if (entries.length === 0) return null;

  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
        <History className="size-3" aria-hidden="true" />
        Recent:
      </span>
      {entries.map((entry) => {
        const Icon = entry.kind === "wallet" ? Wallet : Coins;
        return (
          <Link
            key={entry.address}
            href={`/${entry.kind}/${entry.address}`}
            className="inline-flex items-center gap-1.5 rounded-full border border-border px-2.5 py-1 text-xs text-muted-foreground transition-colors hover:border-foreground/30 hover:text-foreground"
          >
            <Icon className="size-3" aria-hidden="true" />
            {entry.label}
          </Link>
        );
      })}
    </div>
  );
}
