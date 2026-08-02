import Link from "next/link";
import { ActivitySquare } from "lucide-react";
import { ThemeToggle } from "@/components/theme-toggle";

export function SiteHeader() {
  return (
    <header className="sticky top-0 z-40 border-b border-border/60 bg-background/85 backdrop-blur supports-[backdrop-filter]:bg-background/70">
      <div className="mx-auto flex h-14 max-w-7xl items-center justify-between px-4 sm:px-6">
        <Link href="/" className="flex items-center gap-2 font-semibold tracking-tight">
          <ActivitySquare className="size-5 text-[var(--series-1)]" aria-hidden="true" />
          <span>Solana Analytics</span>
        </Link>
        <nav className="flex items-center gap-1 text-sm">
          <Link
            href="/architecture"
            className="rounded-md px-3 py-2 text-muted-foreground transition-colors hover:text-foreground"
          >
            Architecture
          </Link>
          <ThemeToggle />
        </nav>
      </div>
    </header>
  );
}
