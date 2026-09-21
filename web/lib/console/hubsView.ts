import type { HubRecord } from "@/lib/api/fixtures/s8/hubs";

export interface HubAssignmentRow {
  hubId: string;
  name: string;
  tier: string;
  powered: boolean;
  vehiclesAssigned: number;
  kwCommitted: number;
  kwhCommitted: number;
  queueLength: number;
}

/** One table row per hub (emergency "Hubs" bottom tab, docs/briefs/S8-lumen-web.md item 4). */
export function hubAssignmentRows(hubs: HubRecord[]): HubAssignmentRow[] {
  return hubs.map((h) => ({
    hubId: h.hub_id,
    name: h.name,
    tier: h.tier,
    powered: h.powered,
    vehiclesAssigned: h.assigned.length,
    kwCommitted: h.kw_committed,
    kwhCommitted: h.kwh_committed,
    queueLength: h.queue.length,
  }));
}

/** Total kW committed to resilience hubs across the run, city-wide. */
export function totalCommittedKw(hubs: HubRecord[]): number {
  return hubs.reduce((sum, h) => sum + h.kw_committed, 0);
}

/** Count of hubs whose own cell currently has power. */
export function poweredHubCount(hubs: HubRecord[]): number {
  return hubs.filter((h) => h.powered).length;
}
