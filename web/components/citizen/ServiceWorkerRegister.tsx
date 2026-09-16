"use client";

import { useEffect } from "react";

/** Registers `public/sw.js` once per citizen session (docs/briefs/S7-lumen-web.md item 6).
 * Silently no-ops where service workers aren't available (unsupported browser, non-HTTPS dev
 * origin some browsers restrict) — offline support degrades, the app still works online. */
export function ServiceWorkerRegister() {
  useEffect(() => {
    if (!("serviceWorker" in navigator)) return;
    // Scoped to /citizen/ (S7 fix round item 1) so it never controls /console -- an unscoped SW
    // was caching the operator console's cross-origin GET /runs/{id} stale-while-revalidate,
    // leaving the console permanently one poll behind. See next.config.ts's Service-Worker-Allowed
    // header, required because sw.js is served from the origin root.
    navigator.serviceWorker.register("/sw.js", { scope: "/citizen/" }).catch(() => {
      // Offline precache is a progressive enhancement, not a hard requirement.
    });
  }, []);

  return null;
}
