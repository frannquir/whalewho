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
import { TokenIdentity } from "@/components/data/token-identity";
import { EmptyState } from "@/components/data/error-state";
import { formatAmount, formatUsd } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { Holding } from "@/lib/api/types";

type SortKey = "amount" | "price_usd" | "value_usd";

const COLUMNS: { key: SortKey; label: string }[] = [
  { key: "amount", label: "Amount" },
  { key: "price_usd", label: "Price" },
  { key: "value_usd", label: "Value" },
];

function toNumber(v: string | null | undefined): number {
  if (v === null || v === undefined) return Number.NEGATIVE_INFINITY;
  return Number(v);
}

export function HoldingsTable({ holdings }: { holdings: Holding[] }) {
  const router = useRouter();
  const [sortKey, setSortKey] = useState<SortKey>("value_usd");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");

  const total = useMemo(
    () => holdings.reduce((s, h) => s + (h.value_usd ? Number(h.value_usd) : 0), 0),
    [holdings],
  );

  const rows = useMemo(() => {
    return [...holdings].sort((a, b) => {
      const av = toNumber(a[sortKey]);
      const bv = toNumber(b[sortKey]);
      return sortDir === "asc" ? av - bv : bv - av;
    });
  }, [holdings, sortKey, sortDir]);

  function toggleSort(key: SortKey) {
    if (key === sortKey) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortKey(key);
      setSortDir("desc");
    }
  }

  if (holdings.length === 0) {
    return <EmptyState title="No priced positions" detail="This wallet has no token balances we could price." />;
  }

  return (
    <div className="overflow-x-auto rounded-lg border">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Token</TableHead>
            {COLUMNS.map((col) => (
              <TableHead key={col.key} className="text-right">
                <button
                  type="button"
                  onClick={() => toggleSort(col.key)}
                  className="inline-flex flex-row-reverse items-center gap-1 hover:text-foreground"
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
            <TableHead className="text-right">% of portfolio</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((h) => {
            const pct = total > 0 && h.value_usd ? (Number(h.value_usd) / total) * 100 : 0;
            return (
              <TableRow
                key={h.mint}
                tabIndex={0}
                role="link"
                aria-label={`Open ${h.symbol ?? h.mint}`}
                className="cursor-pointer focus-visible:bg-muted/50 focus-visible:outline-none"
                onClick={() => router.push(`/token/${h.mint}`)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") router.push(`/token/${h.mint}`);
                }}
              >
                <TableCell>
                  <TokenIdentity logoUri={h.logo_uri} symbol={h.symbol} name={h.name} />
                </TableCell>
                <TableCell className="text-right tabular-nums">{formatAmount(h.amount)}</TableCell>
                <TableCell className="text-right tabular-nums">{formatUsd(h.price_usd)}</TableCell>
                <TableCell className="text-right tabular-nums">{formatUsd(h.value_usd)}</TableCell>
                <TableCell className={cn("text-right tabular-nums", pct < 1 && "text-muted-foreground")}>
                  {pct.toFixed(1)}%
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </div>
  );
}
