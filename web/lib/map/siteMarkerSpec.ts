import type { components } from "@/lib/api/types";
import { TIER_COLOR } from "@/lib/colors";
import { GLYPHS, type GlyphKind, type MarkerIconSpec } from "./siteGlyphs";

type Site = components["schemas"]["Site"];

function isGlyphKind(kind: string): kind is GlyphKind {
  return Object.prototype.hasOwnProperty.call(GLYPHS, kind);
}

/**
 * Marker spec for one `Site`, per the "Site markers" table in docs/design/README.md — ported from
 * `site_marker()` in build_realmap.py. Returns null for a kind not drawn as a map pictogram this
 * round: T1 shelters keep their existing dot (`buildSitesLayer`'s `ScatterplotLayer`, unchanged), and
 * pharmacy/fuel/supermarket/industrial/charger (zoom ≥ 13 only, not currently reachable at the
 * console's default zoom) are an explicitly skipped follow-up — see the S5 round-3 report.
 */
export function siteMarkerSpec(site: Pick<Site, "kind" | "tier" | "opaque">): MarkerIconSpec | null {
  if (site.tier === "T0") {
    const kind = isGlyphKind(site.kind) ? site.kind : "hospital";
    return { kind, shape: "circle", bg: TIER_COLOR.T0, ink: "#ffffff" };
  }
  if (site.tier === "T0D" && !site.opaque) {
    const kind = isGlyphKind(site.kind) ? site.kind : "police";
    return { kind, shape: "circle", bg: TIER_COLOR.T0D, ink: "#ffffff" };
  }
  return null;
}

const SMALL_TIER_KINDS: Record<string, GlyphKind> = {
  pharmacy: "pharmacy",
  fuel: "fuel",
  supermarket: "supermarket",
  industrial: "industrial",
  charger: "charger",
};

/**
 * Small-tier pictogram spec (pharmacy/fuel/supermarket/industrial/charger) — "hidden | shown at zoom
 * ≥ 13" per docs/design/README.md's site-marker table, 10 px, circle in the site's own tier colour.
 * Returns null for any other kind (T0/T0D go through `siteMarkerSpec`, T1 shelters through the plain
 * dot / stroke-only house). Chargers are gated separately on the Chargers layer toggle by the caller.
 */
export function smallTierMarkerSpec(site: Pick<Site, "kind" | "tier">): MarkerIconSpec | null {
  const kind = SMALL_TIER_KINDS[site.kind];
  if (!kind) return null;
  const bg = site.tier in TIER_COLOR ? TIER_COLOR[site.tier] : TIER_COLOR.T4;
  return { kind, shape: "circle", bg, ink: "#ffffff" };
}

/** Defence (opaque T0D) sites: rotated-square outline + star, one marker per cell — see `site_marker`'s
 * `seen_defence` dedup in build_realmap.py (several defence sites can share one cell). */
export const DEFENCE_SPEC: MarkerIconSpec = { kind: "defence", shape: "defence", bg: TIER_COLOR.T0D, ink: TIER_COLOR.T0D };

export function dedupeDefenceSites<T extends Pick<Site, "cell_id" | "tier" | "opaque">>(sites: T[]): T[] {
  const seenCells = new Set<string>();
  return sites.filter((s) => {
    if (!(s.tier === "T0D" && s.opaque)) return false;
    if (seenCells.has(s.cell_id)) return false;
    seenCells.add(s.cell_id);
    return true;
  });
}
