"use client";

import { useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { Search } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { isValidSolanaAddress } from "@/lib/domain/solana";
import { truncateAddress } from "@/lib/format";
import { cn } from "@/lib/utils";

const EXAMPLES: { label: string; kind: "token" | "wallet"; value: string }[] = [
  { label: "Bonk (token)", kind: "token", value: "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263" },
  { label: "USDC (token)", kind: "token", value: "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v" },
  { label: "Sample wallet", kind: "wallet", value: "86xCnPeV69n6t3DnyGvkKobf9FdN2H9oiVDdaMpo2MMY" },
];

// The API has no "resolve this address" endpoint, so a token vs. wallet mint
// can't be told apart client-side — we route to /token first since that's the
// more common lookup, with a wallet fallback link surfaced in its 404 state.
export function AddressSearch({ className }: { className?: string }) {
  const router = useRouter();
  const [value, setValue] = useState("");
  const [error, setError] = useState<string | null>(null);

  function go(kind: "token" | "wallet", address: string) {
    router.push(`/${kind}/${address}`);
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    const trimmed = value.trim();
    if (!trimmed) {
      setError("Enter a wallet address or token mint.");
      return;
    }
    if (!isValidSolanaAddress(trimmed)) {
      setError("That doesn't look like a valid Solana address (base58, 32–44 characters).");
      return;
    }
    setError(null);
    go("token", trimmed);
  }

  return (
    <div className={cn("w-full", className)}>
      <form onSubmit={handleSubmit} className="flex gap-2" role="search">
        <div className="relative flex-1">
          <Search
            className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
            aria-hidden="true"
          />
          <Input
            value={value}
            onChange={(e) => {
              setValue(e.target.value);
              if (error) setError(null);
            }}
            placeholder="Search a wallet address or token mint…"
            className="pl-9"
            aria-label="Wallet address or token mint"
            aria-invalid={Boolean(error)}
            aria-describedby={error ? "address-search-error" : undefined}
          />
        </div>
        <Button type="submit">Search</Button>
      </form>
      {error && (
        <p id="address-search-error" role="alert" className="mt-2 text-sm text-[var(--status-critical)]">
          {error}
        </p>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <span className="text-xs text-muted-foreground">Try:</span>
        {EXAMPLES.map((ex) => (
          <button
            key={ex.value}
            type="button"
            onClick={() => go(ex.kind, ex.value)}
            className="rounded-full border border-border px-2.5 py-1 font-mono text-xs text-muted-foreground transition-colors hover:border-foreground/30 hover:text-foreground"
          >
            {ex.label} · {truncateAddress(ex.value, 4)}
          </button>
        ))}
      </div>
    </div>
  );
}
