import Image from "next/image";
import { Coins } from "lucide-react";

export function TokenIdentity({
  logoUri,
  symbol,
  name,
  size = 24,
}: {
  logoUri?: string | null;
  symbol?: string | null;
  name?: string | null;
  size?: number;
}) {
  return (
    <div className="flex min-w-0 items-center gap-2.5">
      <span
        className="relative flex shrink-0 items-center justify-center overflow-hidden rounded-full bg-muted"
        style={{ width: size, height: size }}
      >
        {logoUri ? (
          <Image
            src={logoUri}
            alt=""
            fill
            sizes={`${size}px`}
            className="object-cover"
            unoptimized
          />
        ) : (
          <Coins className="size-1/2 text-muted-foreground" aria-hidden="true" />
        )}
      </span>
      <span className="min-w-0">
        <span className="block truncate font-medium leading-tight">{symbol ?? "—"}</span>
        {name && <span className="block truncate text-xs leading-tight text-muted-foreground">{name}</span>}
      </span>
    </div>
  );
}
