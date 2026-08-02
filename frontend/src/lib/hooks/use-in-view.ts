"use client";

import { useEffect, useRef, useState } from "react";

/**
 * Reports whether the element has ever entered the viewport.
 *
 * Used to gate per-row network calls: a 20-row table that fetches a sparkline
 * per row fires 20 parallel requests on mount, which is invisible against a
 * local cache and ruinous against a 1 req/s provider tier. Once true it stays
 * true, so scrolling away never discards data already fetched.
 */
export function useInView<T extends HTMLElement = HTMLDivElement>(
  rootMargin = "120px",
): { ref: React.RefObject<T | null>; inView: boolean } {
  const ref = useRef<T | null>(null);
  const [inView, setInView] = useState(false);

  useEffect(() => {
    if (inView) return; // already triggered; nothing left to observe
    const el = ref.current;
    if (!el) return;

    const observer = new IntersectionObserver(
      (entries) => {
        if (entries[0]?.isIntersecting) setInView(true);
      },
      { rootMargin },
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, [inView, rootMargin]);

  return { ref, inView };
}
