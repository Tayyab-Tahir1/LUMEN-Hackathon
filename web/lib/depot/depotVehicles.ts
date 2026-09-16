/**
 * Per-vehicle depot rows (depot.png shows individual buses/vans; `domain/ders.py`'s EVCluster is
 * explicit that "the MILP dispatches clusters, not individual vehicles" -- there is no per-vehicle
 * telemetry in this project). This module disaggregates one cluster into N illustrative rows for
 * display only, deterministically seeded so the same cluster+tick always renders the same table --
 * the same "illustrative, not measured" convention `sim/lumen_sim/api/personas.py` uses for its
 * per-hour shapes, just done client-side for a UI table instead of server-side for an API payload.
 */

export interface DepotClusterInput {
  assetId: string;
  cellId: string;
  fleetType: "bus" | "van";
  nVehicles: number;
  capacityKwhTotal: number;
  chargerKw: number | null;
  liveSocFraction: number | null; // from tick.der (0-1), null if no live run
  liveSetpointKw: number | null; // signed, negative = discharge/export
}

export interface DepotVehicleRow {
  vehicleId: string;
  clusterId: string;
  cellId: string;
  fleetType: "bus" | "van";
  modelLabel: string;
  bay: string;
  socPct: number;
  energyKwh: number;
  capacityKwh: number;
  chargerKw: number;
  state: "discharging" | "charging" | "idle";
  committedKwh: number | null;
}

const MODEL_LABEL: Record<"bus" | "van", string> = { bus: "Solaris Urbino 12 E", van: "e-Crafter" };
const PREFIX: Record<"bus" | "van", string> = { bus: "TLT", van: "VAN" };

// mulberry32 -- a small deterministic PRNG (not for anything security-sensitive) seeded from the
// cluster+vehicle-index string so re-renders of the same tick show the same jittered fleet.
function seededRandom(seedStr: string): () => number {
  let seed = 0;
  for (let i = 0; i < seedStr.length; i++) seed = (Math.imul(seed, 31) + seedStr.charCodeAt(i)) | 0;
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function synthesizeDepotVehicles(cluster: DepotClusterInput, maxRows = 40): DepotVehicleRow[] {
  const n = Math.min(cluster.nVehicles, maxRows);
  const capacityPerVehicle = cluster.nVehicles > 0 ? cluster.capacityKwhTotal / cluster.nVehicles : 0;
  const meanSoc = cluster.liveSocFraction ?? 0.65;
  const chargerKwPerVehicle = cluster.chargerKw ?? 0;
  const state: DepotVehicleRow["state"] =
    cluster.liveSetpointKw == null || Math.abs(cluster.liveSetpointKw) < 0.5
      ? "idle"
      : cluster.liveSetpointKw < 0
        ? "discharging"
        : "charging";

  const rows: DepotVehicleRow[] = [];
  for (let i = 0; i < n; i++) {
    const rand = seededRandom(`${cluster.assetId}-${i}`);
    const jitter = (rand() - 0.5) * 0.3; // +/-15 percentage points around the cluster mean
    const socPct = Math.round(Math.min(97, Math.max(8, (meanSoc + jitter) * 100)));
    const energyKwh = Math.round((socPct / 100) * capacityPerVehicle);
    rows.push({
      // `${prefix}-${assetId}-${i}` (S7 fix round item 8) -- the previous `1000 + rand()*900` could
      // collide across vehicles in the same cluster (or across clusters sharing a fleet type),
      // which broke React's `key` uniqueness in VehicleTable.
      vehicleId: `${PREFIX[cluster.fleetType]}-${cluster.assetId}-${i}`,
      clusterId: cluster.assetId,
      cellId: cluster.cellId,
      fleetType: cluster.fleetType,
      modelLabel: MODEL_LABEL[cluster.fleetType],
      bay: cluster.fleetType === "bus" ? `Bay ${i + 1}` : "Yard",
      socPct,
      energyKwh,
      capacityKwh: Math.round(capacityPerVehicle),
      chargerKw: chargerKwPerVehicle,
      state: socPct <= 20 && state !== "charging" ? "idle" : state,
      committedKwh: state === "discharging" ? Math.round(energyKwh * 0.7) : null,
    });
  }
  return rows.sort((a, b) => b.socPct - a.socPct);
}
