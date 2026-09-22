"use client";

import { useState } from "react";

/** A piece of page state that's also a URL query param -- reading the initial value from
 * `window.location.search` on mount (so a shared/pre-configured link, e.g. for a stage demo beat,
 * opens directly into the right state) and pushing every update back onto the URL via
 * `replaceState` (no history entry per change). Shared between `/console` and `/replay`
 * (docs/briefs/S9-lumen-demo.md item 6: "the URL with query params that opens it pre-configured"). */
export function useUrlParam(key: string, fallback: string) {
  const [value, setValue] = useState(() => {
    if (typeof window === "undefined") return fallback;
    return new URLSearchParams(window.location.search).get(key) ?? fallback;
  });
  const update = (next: string) => {
    setValue(next);
    const params = new URLSearchParams(window.location.search);
    params.set(key, next);
    window.history.replaceState(null, "", `?${params.toString()}`);
  };
  return [value, update] as const;
}
