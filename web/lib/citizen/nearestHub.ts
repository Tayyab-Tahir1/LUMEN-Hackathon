/** Nearest resilience hub for the crisis-mode card (citizen-crisis.png). No routing graph is
 * available client-side, so "walking distance" is straight-line (haversine) from the resident's
 * cell centroid to the site -- an approximation, not a routed distance, same honesty convention
 * as this project's other "illustrative, not measured" figures. */

interface HubSite {
  id: string;
  name: string;
  kind: string;
  lat: number;
  lon: number;
  cell_id: string;
  opaque: boolean;
}
interface HubCell {
  id: string;
  centroid_lat: number;
  centroid_lon: number;
}
interface HubCity {
  sites: HubSite[];
  cells: HubCell[];
}

export interface NearestHub {
  siteId: string;
  name: string;
  distanceM: number;
  /** Whether the hub's own cell currently has power, from the live run's latest tick.
   * `null` when no run is linked yet (`?run=` param, see `currentRun.ts`) -- unlike the console,
   * the PWA has no session by default, so "we don't know yet" is a real, distinct state from
   * "not powered" (S7 fix round item 13). */
  powered: boolean | null;
}

const EARTH_RADIUS_M = 6_371_000;

// S7 fix round item 13: the twin's actual site data has no `kind === "shelter"` rows at all (that
// string never appears in `GET /cities/{id}`'s sites -- confirmed against the live Tallinn twin) --
// the console's own "T1 shelter (school, hall)" map legend already lumps these kinds together as
// the walk-in capacity a resident could actually reach. Matching that vocabulary, not a kind this
// dataset never produces, is what actually returns a hub instead of "none registered".
const HUB_SITE_KINDS = new Set(["resilience_centre", "community_centre", "sports_hall", "school"]);

function haversineMeters(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const toRad = (deg: number) => (deg * Math.PI) / 180;
  const dLat = toRad(lat2 - lat1);
  const dLon = toRad(lon2 - lon1);
  const a =
    Math.sin(dLat / 2) ** 2 + Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLon / 2) ** 2;
  return 2 * EARTH_RADIUS_M * Math.asin(Math.sqrt(a));
}

/** Nearest walk-in resilience hub (`HUB_SITE_KINDS`), preferring one the live run currently shows
 * as powered when a run is linked. Opaque (defence-critical) sites are excluded -- they carry no
 * public detail. `isCellPowered` is optional: without a linked run there's nothing to check
 * against, and every candidate's `powered` comes back `null` rather than a guessed `false`. */
export function nearestHub(
  city: HubCity,
  cellId: string,
  isCellPowered: ((cellId: string) => boolean) | null = null,
): NearestHub | null {
  const cell = city.cells.find((c) => c.id === cellId);
  if (!cell) return null;

  let bestPowered: NearestHub | null = null;
  let bestAny: NearestHub | null = null;
  for (const site of city.sites) {
    if (!HUB_SITE_KINDS.has(site.kind) || site.opaque) continue;
    const distanceM = haversineMeters(cell.centroid_lat, cell.centroid_lon, site.lat, site.lon);
    const powered = isCellPowered ? isCellPowered(site.cell_id) : null;
    const candidate: NearestHub = { siteId: site.id, name: site.name, distanceM, powered };
    if (!bestAny || distanceM < bestAny.distanceM) bestAny = candidate;
    if (powered && (!bestPowered || distanceM < bestPowered.distanceM)) bestPowered = candidate;
  }
  // Prefer the nearest known-powered hub; fall back to the nearest hub overall (its own `powered`
  // field still tells the caller honestly whether that's known-unpowered or just unknown).
  return bestPowered ?? bestAny;
}
