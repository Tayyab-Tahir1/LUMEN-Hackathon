import type { TickRecord } from "./ringBuffer";
import type { CellState, Tier } from "@/lib/colors";
import { TIER_ORDER } from "@/lib/colors";
import type { components } from "@/lib/api/types";

type DerInventoryResponse = components["schemas"]["DerInventoryResponse"];

export interface CellStateMap {
  [cellId: string]: CellState;
}

const ESSENTIAL_SHED_EPSILON_KW = 1e-6;

/**
 * Per-cell display state for the emergency-mode map fill — island (full/partial) / rotation-on / dark,
 * per docs/design/README.md's map token line. Plain grid-connected cells get no entry here and fall
 * back to "dark" at the call site: painting every `energised_cell_ids` cell the same green as an
 * island (the S5 round-2 bug — `cellFillForState` mapped "energised" straight to island green) makes
 * the whole city look islanded, since almost all cells are normally energised.
 *
 * `tick.islands[]` entries carry `dark_cell_ids` (the island's de-energised member cells, pooling DER)
 * and `transit_cell_ids` (energised passthrough cells that carry the flow to the anchor). S5 final round
 * item 1: `islandFlows.ts` already only draws ties between an island's `dark ∪ transit` member set — a
 * fill that only ever coloured `dark_cell_ids` left transit cells on every flow tie looking plain "dark"
 * even though a flow line visibly ran through them, an internal contradiction the supervisor's
 * screenshot review caught ("chip says 2 islands... yet arrowed flow lines cover the entire city"). The
 * fix is to widen the fill to the SAME member set the flows already use, not narrow the flows: every
 * member cell renders green — full alpha if its own essential demand is being met (served, `essential_
 * shed_kw` ≈ 0), dimmer alpha if it's still being shed (insufficient DER) — but never plain "dark".
 *
 * `forced_off_cell_ids` cells render "rotation-on" (olive): under a tier-exempt rotation baseline
 * (`engine/baselines.py`'s `RotatingBaseline`), a forced-off cell keeps its essential (T0-T2) tiers on
 * a priority feeder and only its T3/T4 comfort is cut — so it's still "on" for what the legend cares
 * about, just distinct from a DER-pooling island. `lumen_milp` never sets this (see `optim/controller.py`
 * — its `Actions` has no whole-cell cuts), so this bucket is empty for the console's default controller.
 */
export function cellStateSelector(tick: TickRecord | undefined): CellStateMap {
  if (!tick) return {};
  const essentialShedByCell = new Map<string, number>();
  for (const c of tick.cells) {
    essentialShedByCell.set(c.cell_id, (essentialShedByCell.get(c.cell_id) ?? 0) + c.essential_shed_kw);
  }

  const out: CellStateMap = {};
  for (const island of tick.islands) {
    for (const cellId of [...island.dark_cell_ids, ...island.transit_cell_ids]) {
      const served = (essentialShedByCell.get(cellId) ?? 0) <= ESSENTIAL_SHED_EPSILON_KW;
      out[cellId] = served ? "islanded" : "islanded_partial";
    }
  }
  for (const cellId of tick.forced_off_cell_ids) {
    if (!(cellId in out)) out[cellId] = "forced_off";
  }
  return out;
}

export interface FleetStripRow {
  /** Σ n_vehicles across the DER inventory's ev_cluster rows, or null until `ders` is supplied. */
  enrolled: number | null;
  /** Σ n_vehicles × this tick's availability (join on asset_id), or null until `ders` is supplied. */
  pluggedIn: number | null;
  /** Σ n_vehicles × availability × v2g_share (join on asset_id, rounded) — VEHICLES, not cluster
   * rows (S5 final round item 3: this used to count DER cluster records, not vehicles — a city with
   * a handful of clusters and thousands of enrolled vehicles showed a nonsense "118"). Null until
   * `ders` is supplied, same as the other inventory-joined fields. */
  v2gAvailable: number | null;
  /** Σ soc × v2g_pool_kwh (join on asset_id), or null until `ders` is supplied. */
  v2gAvailableKwh: number | null;
  discharging: number;
  dischargingKw: number;
  /** bus/van clusters' Σ n_vehicles × availability, or null until `ders` is supplied. */
  busesAtDepot: number | null;
}

/**
 * Aggregates one tick's EV-cluster DER records (live: availability, soc, setpoint, produced_kw)
 * against the run-invariant DER inventory (`GET /cities/{id}/ders` — n_vehicles, fleet_type,
 * v2g_pool_kwh, v2g_share, joined by `asset_id`) into the fleet strip's headline numbers, per the S5
 * round-4/final-round exact formulas. `ders` is optional so this still degrades to nulls ("—" in the
 * UI) while `useDersQuery` is loading, rather than rendering a bogus 0.
 */
export function fleetStripSelector(tick: TickRecord | undefined, ders?: DerInventoryResponse): FleetStripRow {
  const evClusters = tick?.der.filter((d) => d.kind === "ev_cluster") ?? [];
  let discharging = 0;
  let dischargingKw = 0;
  for (const d of evClusters) {
    if ((d.produced_kw ?? 0) > 0) {
      discharging += 1;
      dischargingKw += d.produced_kw;
    }
  }

  // `enrolled` is a static inventory sum, independent of any tick — computed even before the first
  // tick streams in. `pluggedIn`/`v2gAvailable`/`v2gAvailableKwh`/`busesAtDepot` join against live
  // per-tick availability/soc, so those stay null until both `ders` AND a tick are available.
  let enrolled: number | null = null;
  let pluggedIn: number | null = null;
  let v2gAvailable: number | null = null;
  let v2gAvailableKwh: number | null = null;
  let busesAtDepot: number | null = null;
  if (ders) {
    const inventoryEvRows = ders.ders.filter((r) => r.kind === "ev_cluster");
    enrolled = inventoryEvRows.reduce((s, r) => s + (r.n_vehicles ?? 0), 0);
    if (tick) {
      const tickByAssetId = new Map(tick.der.map((d) => [d.asset_id, d]));
      pluggedIn = inventoryEvRows.reduce((s, r) => s + (r.n_vehicles ?? 0) * (tickByAssetId.get(r.asset_id)?.availability ?? 0), 0);
      v2gAvailable = inventoryEvRows.reduce(
        (s, r) => s + (r.n_vehicles ?? 0) * (tickByAssetId.get(r.asset_id)?.availability ?? 0) * (r.v2g_share ?? 0),
        0,
      );
      v2gAvailableKwh = inventoryEvRows.reduce((s, r) => s + (tickByAssetId.get(r.asset_id)?.soc ?? 0) * (r.v2g_pool_kwh ?? 0), 0);
      busesAtDepot = inventoryEvRows
        .filter((r) => r.fleet_type === "bus" || r.fleet_type === "van")
        .reduce((s, r) => s + (r.n_vehicles ?? 0) * (tickByAssetId.get(r.asset_id)?.availability ?? 0), 0);
    }
  }

  return { enrolled, pluggedIn, v2gAvailable, v2gAvailableKwh, discharging, dischargingKw, busesAtDepot };
}

/** Rated V2G-capable discharge power across every EV cluster (Σ power_kw × v2g_share, kW) -- the
 * map header's "N MW V2G flexibility" chip. A run-invariant CAPACITY figure (like `fleetStripSelector`'s
 * `enrolled`), not gated on live availability/SoC, matching the chip's own "flexibility" framing
 * (what COULD flow, not what's flowing this tick). `null` until `ders` is supplied -- this used to
 * be a hardcoded "21.4 MW" string that silently showed the same number on every city regardless of
 * fleet size (supervisor follow-up: caught because Helsinki/Valencia's screenshots showed the
 * identical figure despite very different DER inventories). */
export function v2gFlexibilityKwSelector(ders?: DerInventoryResponse): number | null {
  if (!ders) return null;
  return ders.ders.filter((r) => r.kind === "ev_cluster").reduce((s, r) => s + (r.power_kw ?? 0) * (r.v2g_share ?? 0), 0);
}

export interface GensetFleetRow {
  onCount: number;
  onKw: number;
  fuelMedianHours: number | null;
  fuelMinHours: number | null;
}

/**
 * Gensets on / total kW / fuel-hours-remaining median+min, from DER records (kind === "genset").
 *
 * `fuel_kwh / genset_level_kw` blows up toward infinity as a genset's dispatched level approaches
 * zero (S5 final round item 2 — a screenshot showed "fuel med 9937844823…h"): a genset can be marked
 * `genset_on` at a near-zero setpoint while still holding a full tank. Each asset's own rated
 * `fuel_hours` from the DER inventory (`GET /cities/{id}/ders`, joined by `asset_id`) is a real,
 * physical ceiling — the tank can't have MORE hours of runway left than its full-tank rating — so every
 * computed figure is clamped to it when the inventory is available; `formatHours` catches the
 * remaining non-finite/astronomical cases (e.g. before `ders` has loaded) at render time regardless.
 */
export function gensetFleetSelector(tick: TickRecord | undefined, ders?: DerInventoryResponse): GensetFleetRow {
  if (!tick) return { onCount: 0, onKw: 0, fuelMedianHours: null, fuelMinHours: null };
  const gensets = tick.der.filter((d) => d.kind === "genset" && d.genset_on);
  const onKw = gensets.reduce((s, d) => s + (d.genset_level_kw ?? 0), 0);
  const ratedFuelHoursByAssetId = new Map(
    (ders?.ders ?? []).filter((r) => r.kind === "genset").map((r) => [r.asset_id, r.fuel_hours ?? Infinity]),
  );
  const fuelHours = gensets
    .map((d) => {
      const levelKw = d.genset_level_kw ?? 0;
      const fuelKwh = d.fuel_kwh;
      if (levelKw <= 0 || fuelKwh == null) return null;
      return Math.min(fuelKwh / levelKw, ratedFuelHoursByAssetId.get(d.asset_id) ?? Infinity);
    })
    .filter((h): h is number => h !== null)
    .sort((a, b) => a - b);
  const median = fuelHours.length ? fuelHours[Math.floor(fuelHours.length / 2)] : null;
  return { onCount: gensets.length, onKw, fuelMedianHours: median, fuelMinHours: fuelHours[0] ?? null };
}

export interface EssentialServedRow {
  servedKw: number;
  totalKw: number;
}

/** Essential served / total demand (served + shed) across every cell, for the fleet strip's KPI. */
export function essentialServedSelector(tick: TickRecord | undefined): EssentialServedRow {
  if (!tick) return { servedKw: 0, totalKw: 0 };
  const servedKw = tick.cells.reduce((s, c) => s + c.essential_served_kw, 0);
  const shedKw = tick.cells.reduce((s, c) => s + c.essential_shed_kw, 0);
  return { servedKw, totalKw: servedKw + shedKw };
}

export interface CapacityRunwayPoint {
  hour: number;
  totalAvailableKw: number;
  essentialDemandKw: number;
}

/** Client-side mirror of `data/synth_fleet.py`'s per-fleet-type owner reserve floors (`PRIVATE_
 * RESERVE_SOC_MEAN` = 0.3, bus/van/taxi = 0.2) — not exposed via the DER inventory API, so this is a
 * documented approximation, same convention as the flow-width proxy in `islandFlows.ts`. Below this
 * SoC an EV owner's own reserve makes the vehicle unavailable for dispatch this tick. */
const EV_RESERVE_SOC_FLOOR: Record<string, number> = { private: 0.3, bus: 0.2, van: 0.2, taxi: 0.2 };
const DEFAULT_EV_RESERVE_SOC_FLOOR = 0.2;
/** Batteries have no owner-reserve concept — just a basic can't-discharge-from-empty floor. */
const BATTERY_SOC_FLOOR = 0.05;

/**
 * Total-available vs essential-demand series for the capacity runway chart — NOT a stacked area.
 * `totalAvailableKw` is Σ DISPATCHABLE DER power (S5 final round item 4: this used to sum `produced_kw`
 * — CURRENT discharge, which is ~0 whenever nothing is actively being dispatched, e.g. every
 * normal-mode tick, so the chart drew "available" pinned near zero even with the whole fleet sitting
 * idle and chargeable): EV clusters' rated `power_kw` × this tick's availability, zeroed below the
 * fleet-type's owner-reserve SoC floor; batteries' rated `power_kw`, zeroed below a basic
 * can't-discharge-from-empty floor; gensets' rated `power_kw`, zeroed only once their fuel is actually
 * exhausted (`fuel_hours` <= 0) — a genset that's off but fuelled is still "available", it just needs
 * starting. Needs the DER inventory (`ders`) for the rated `power_kw`/`fuel_hours`/`fleet_type` figures
 * — `TickRecord.der` alone only carries live state, not ratings — so without `ders` this returns 0
 * (the chart's own empty state) rather than falling back to the old, misleading `produced_kw` sum.
 */
export function capacityRunwaySelector(ticks: TickRecord[], ders?: DerInventoryResponse, tickHours = 0.25): CapacityRunwayPoint[] {
  const inventoryRows = ders?.ders ?? [];
  return ticks.map((t) => {
    const tickByAssetId = new Map(t.der.map((d) => [d.asset_id, d]));
    let totalAvailableKw = 0;
    for (const r of inventoryRows) {
      const live = tickByAssetId.get(r.asset_id);
      const powerKw = r.power_kw ?? 0;
      if (r.kind === "ev_cluster") {
        const floor = EV_RESERVE_SOC_FLOOR[r.fleet_type ?? ""] ?? DEFAULT_EV_RESERVE_SOC_FLOOR;
        if ((live?.soc ?? 1) > floor) totalAvailableKw += powerKw * (live?.availability ?? 0);
      } else if (r.kind === "battery") {
        if ((live?.soc ?? 1) > BATTERY_SOC_FLOOR) totalAvailableKw += powerKw;
      } else if (r.kind === "genset") {
        if ((r.fuel_hours ?? Infinity) > 0) totalAvailableKw += powerKw;
      }
    }
    const essentialDemandKw = t.cells.reduce((sum, c) => sum + c.essential_served_kw + c.essential_shed_kw, 0);
    return { hour: t.tick * tickHours, totalAvailableKw, essentialDemandKw };
  });
}

const SHORTFALL_MIN_FRACTION = 0.01;
const SHORTFALL_MIN_KW = 5;

/** `CellTierRecord.tier` is typed `string` on the wire (not the `Tier` union) — narrow with a real
 * check instead of trusting the server sent one of the six known tiers. */
function isTier(value: string): value is Tier {
  return (TIER_ORDER as readonly string[]).includes(value);
}

/**
 * First-breach survival hours per tier from buffered ticks: the first tick where a tier's essential
 * shed exceeds `max(1% of that tier's essential demand, 5 kW)`, converted to hours (tick × 0.25h).
 * Ticks after the first breach aren't scanned for that tier — survival horizon is a single clock.
 * Only reflects ticks seen so far; prefer the server's `kpis.survival_hours_by_tier` once the run
 * completes (that's the authoritative, full-horizon number).
 */
export function survivalHoursFromBufferedTicks(ticks: TickRecord[], tickHours = 0.25): Partial<Record<Tier, number>> {
  const breached = new Set<Tier>();
  const out: Partial<Record<Tier, number>> = {};
  for (const t of ticks) {
    const byTier = new Map<Tier, { served: number; shed: number }>();
    for (const c of t.cells) {
      if (!isTier(c.tier)) continue;
      const tier = c.tier;
      const row = byTier.get(tier) ?? { served: 0, shed: 0 };
      row.served += c.essential_served_kw;
      row.shed += c.essential_shed_kw;
      byTier.set(tier, row);
    }
    for (const tier of TIER_ORDER) {
      if (breached.has(tier)) continue;
      const row = byTier.get(tier);
      if (!row) continue;
      const demand = row.served + row.shed;
      const threshold = Math.max(demand * SHORTFALL_MIN_FRACTION, SHORTFALL_MIN_KW);
      if (row.shed > threshold) {
        breached.add(tier);
        out[tier] = t.tick * tickHours;
      }
    }
  }
  return out;
}
