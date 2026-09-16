/** Cross-origin API paths the citizen service worker is allowed to cache (S7 fix round item 1).
 * `public/sw.js` duplicates this exact logic (service workers can't import app modules without a
 * bundler step here) -- keep the two in sync; this file is the tested source of truth. Never
 * matches anything containing `/runs/`: the operator console's per-tick polling must never be
 * served from a stale cache. */
export function isAllowlistedApiPath(pathname: string): boolean {
  if (pathname.includes("/runs/")) return false;
  return (
    pathname.startsWith("/consumers/") ||
    pathname === "/cities/tallinn" ||
    pathname.startsWith("/alerts")
  );
}
