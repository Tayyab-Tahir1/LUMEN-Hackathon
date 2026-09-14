import type { TickRecord } from "@/lib/store/ringBuffer";

export interface DispatchRow {
  islandLabel: string;
  assetId: string;
  cellId: string;
  kind: string;
  plannedKw: number;
  appliedKw: number;
  deltaKw: number;
}

/** Dispatch bottom tab: one row per DER asset this tick, joining `tick.der` (kind/cell) against
 * `tick.planned_vs_applied` (the MILP's plan vs what the Stepper actually applied), grouped by which
 * island (if any) the asset's cell belongs to — docs/briefs/S6-lumen-web.md item 3. */
export function dispatchRowsFromTick(tick: TickRecord | undefined): DispatchRow[] {
  if (!tick) return [];
  const cellToIsland = new Map<string, string>();
  tick.islands.forEach((island, i) => {
    for (const cellId of [...island.dark_cell_ids, ...island.transit_cell_ids]) cellToIsland.set(cellId, `I${i + 1}`);
  });
  const plannedByAsset = new Map(tick.planned_vs_applied.map((p) => [p.asset_id, p]));
  const derByAsset = new Map(tick.der.map((d) => [d.asset_id, d]));

  const rows: DispatchRow[] = [];
  for (const [assetId, planned] of plannedByAsset) {
    const der = derByAsset.get(assetId);
    const cellId = der?.cell_id ?? "—";
    rows.push({
      islandLabel: cellToIsland.get(cellId) ?? "Grid-connected",
      assetId,
      cellId,
      kind: der?.kind ?? "—",
      plannedKw: planned.planned_kw,
      appliedKw: planned.applied_kw,
      deltaKw: planned.applied_kw - planned.planned_kw,
    });
  }
  return rows.sort((a, b) => Math.abs(b.appliedKw) - Math.abs(a.appliedKw));
}

export interface DispatchIslandGroup {
  islandLabel: string;
  rows: DispatchRow[];
  totalPlannedKw: number;
  totalAppliedKw: number;
  totalDeltaKw: number;
}

/** Dispatch tab groups (S6 fix round item 7): each island's assets sorted worst-first by |applied|,
 * with a per-island total row; islands are listed before the catch-all "Grid-connected" bucket. */
export function groupDispatchRowsByIsland(rows: DispatchRow[]): DispatchIslandGroup[] {
  const byIsland = new Map<string, DispatchRow[]>();
  for (const row of rows) {
    (byIsland.get(row.islandLabel) ?? byIsland.set(row.islandLabel, []).get(row.islandLabel)!).push(row);
  }
  return [...byIsland.entries()]
    .map(([islandLabel, groupRows]) => ({
      islandLabel,
      rows: [...groupRows].sort((a, b) => Math.abs(b.appliedKw) - Math.abs(a.appliedKw)),
      totalPlannedKw: groupRows.reduce((s, r) => s + r.plannedKw, 0),
      totalAppliedKw: groupRows.reduce((s, r) => s + r.appliedKw, 0),
      totalDeltaKw: groupRows.reduce((s, r) => s + r.deltaKw, 0),
    }))
    .sort((a, b) => {
      if (a.islandLabel === "Grid-connected") return 1;
      if (b.islandLabel === "Grid-connected") return -1;
      return a.islandLabel.localeCompare(b.islandLabel, undefined, { numeric: true });
    });
}

export interface DistrictPowerflowRow {
  districtId: string;
  minPu: number;
  maxPu: number;
  cellCount: number;
}

/** Power flow bottom tab: pandapower's per-cell bus voltages rolled up to district min/max p.u. */
export function districtPowerflowRows(
  busVoltagesPu: Record<string, number> | undefined,
  cellDistrictById: Map<string, string>,
): DistrictPowerflowRow[] {
  if (!busVoltagesPu) return [];
  const byDistrict = new Map<string, number[]>();
  for (const [cellId, pu] of Object.entries(busVoltagesPu)) {
    const districtId = cellDistrictById.get(cellId);
    if (!districtId) continue;
    (byDistrict.get(districtId) ?? byDistrict.set(districtId, []).get(districtId)!).push(pu);
  }
  return [...byDistrict.entries()]
    .map(([districtId, values]) => ({ districtId, minPu: Math.min(...values), maxPu: Math.max(...values), cellCount: values.length }))
    .sort((a, b) => a.minPu - b.minPu);
}
