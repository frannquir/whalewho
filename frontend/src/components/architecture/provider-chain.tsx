import { ArrowRight } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

const CAPABILITY_LABEL: Record<string, string> = {
  get_token_overview: "Token overview",
  get_token_ohlcv: "Candles",
  get_trending_tokens: "Trending",
  get_wallet_holdings: "Wallet holdings",
  get_wallet_trades: "Wallet trades",
};

export function ProviderChain({ routing }: { routing: Record<string, string[]> }) {
  return (
    <div className="flex flex-col gap-2.5">
      {Object.entries(routing).map(([capability, chain]) => (
        <div key={capability} className="flex flex-wrap items-center gap-2 text-sm">
          <span className="w-40 shrink-0 text-muted-foreground">{CAPABILITY_LABEL[capability] ?? capability}</span>
          <div className="flex flex-wrap items-center gap-1.5">
            {chain.map((provider, i) => (
              <span key={provider} className="flex items-center gap-1.5">
                <Badge
                  variant="outline"
                  className={cn(
                    provider === "snapshot" && "border-[var(--status-warning)]/40 text-[var(--status-warning)]",
                  )}
                >
                  {provider}
                </Badge>
                {i < chain.length - 1 && <ArrowRight className="size-3 text-muted-foreground" aria-hidden="true" />}
              </span>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}
