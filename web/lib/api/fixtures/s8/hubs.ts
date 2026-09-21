/**
 * Fixture for `GET /runs/{id}/hubs`, now live on port 8000 (docs/API.md "Mobile hub assignment").
 * Types alias the generated `components["schemas"]` directly (confirmed field-for-field identical
 * to the S8 contract) rather than duplicating them, so there is nothing left to drift.
 */
import type { components } from "@/lib/api/types";

export type AssignedVehicle = components["schemas"]["HubVehicleAssignmentResponse"];
export type QueuedVehicle = components["schemas"]["HubQueueEntry"];
export type HubRecord = components["schemas"]["HubResponse"];
export type HubAssignmentResponse = components["schemas"]["RunHubsResponse"];

export const HUBS_FIXTURE: HubAssignmentResponse = {
  run_id: "fixture-run",
  tick: 32,
  hubs: [
    {
      hub_id: "hub-kesklinna-resilience-1",
      site_id: "site-kesklinna-resilience-1",
      name: "Kesklinna Resilience Centre",
      cell_id: "kesklinna-c11",
      tier: "T0D",
      v2g_capable: true,
      powered: true,
      chargers: 6,
      assigned: [
        { vehicle_id: "EV-2201", source: "checkin", distance_km: 0.8, soc_arrival_pct: 71.0, kw_committed: 7.0, kwh_committed: 14.0 },
        { vehicle_id: "EV-2202", source: "synthetic", distance_km: 1.4, soc_arrival_pct: 58.0, kw_committed: 7.0, kwh_committed: 11.0 },
      ],
      kw_committed: 14.0,
      kwh_committed: 25.0,
      queue: [],
    },
    {
      hub_id: "hub-lasnamae-school-4",
      site_id: "site-lasnamae-school-4",
      name: "Lasnamäe Gümnaasium",
      cell_id: "lasnamae-c04",
      tier: "T1",
      v2g_capable: true,
      powered: false,
      chargers: 4,
      assigned: [{ vehicle_id: "EV-3110", source: "checkin", distance_km: 2.1, soc_arrival_pct: 64.0, kw_committed: 7.0, kwh_committed: 9.0 }],
      kw_committed: 7.0,
      kwh_committed: 9.0,
      queue: [
        { vehicle_id: "EV-3111", distance_km: 2.9 },
        { vehicle_id: "EV-3112", distance_km: 3.4 },
      ],
    },
    {
      hub_id: "hub-noomme-sports-hall",
      site_id: "site-noomme-sports-hall",
      name: "Nõmme Sports Hall",
      cell_id: "nomme-c02",
      tier: "T1",
      v2g_capable: false,
      powered: false,
      chargers: 0,
      assigned: [],
      kw_committed: 0,
      kwh_committed: 0,
      queue: [{ vehicle_id: "EV-4020", distance_km: 4.6 }],
    },
    {
      hub_id: "hub-haabersti-community",
      site_id: "site-haabersti-community",
      name: "Haabersti Community Centre",
      cell_id: "haabersti-c07",
      tier: "T1",
      v2g_capable: true,
      powered: true,
      chargers: 3,
      assigned: [],
      kw_committed: 0,
      kwh_committed: 0,
      queue: [],
    },
    {
      hub_id: "hub-pirita-resilience-2",
      site_id: "site-pirita-resilience-2",
      name: "Pirita Resilience Centre",
      cell_id: "pirita-c01",
      tier: "T0D",
      v2g_capable: true,
      powered: false,
      chargers: 5,
      assigned: [
        { vehicle_id: "EV-5501", source: "synthetic", distance_km: 0.5, soc_arrival_pct: 82.0, kw_committed: 7.0, kwh_committed: 18.0 },
        { vehicle_id: "EV-5502", source: "synthetic", distance_km: 1.1, soc_arrival_pct: 69.0, kw_committed: 7.0, kwh_committed: 15.0 },
        { vehicle_id: "EV-5503", source: "checkin", distance_km: 1.9, soc_arrival_pct: 55.0, kw_committed: 7.0, kwh_committed: 10.0 },
      ],
      kw_committed: 21.0,
      kwh_committed: 43.0,
      queue: [{ vehicle_id: "EV-5504", distance_km: 2.7 }],
    },
  ],
};
