import Link from "next/link";
import { ChevronLeft, ChevronRight } from "lucide-react";

export interface Crumb {
  label: string;
  href?: string;
}

/**
 * Breadcrumbs plus an explicit back affordance. On a page reached by pasting a
 * URL the browser's back button leads out of the site, so the trail doubles as
 * the way in — hence the always-present link to the trending list.
 */
export function Breadcrumbs({ trail }: { trail: Crumb[] }) {
  const parent = [...trail].reverse().find((c) => c.href);

  return (
    <div className="flex items-center gap-2">
      {parent && (
        <Link
          href={parent.href as string}
          className="-ml-1.5 inline-flex items-center gap-0.5 rounded-md px-1.5 py-1 text-sm text-muted-foreground transition-colors hover:bg-muted hover:text-foreground sm:hidden"
        >
          <ChevronLeft className="size-3.5" aria-hidden="true" />
          {parent.label}
        </Link>
      )}
      <nav aria-label="Breadcrumb" className="hidden sm:block">
        <ol className="flex items-center gap-1 text-sm text-muted-foreground">
          {trail.map((crumb, i) => (
            <li key={`${crumb.label}-${i}`} className="flex items-center gap-1">
              {i > 0 && <ChevronRight className="size-3.5 opacity-50" aria-hidden="true" />}
              {crumb.href ? (
                <Link
                  href={crumb.href}
                  className="rounded transition-colors hover:text-foreground"
                >
                  {crumb.label}
                </Link>
              ) : (
                <span className="text-foreground" aria-current="page">
                  {crumb.label}
                </span>
              )}
            </li>
          ))}
        </ol>
      </nav>
    </div>
  );
}
