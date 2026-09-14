import type { TickRecord } from "@/lib/store/ringBuffer";
import { riskStateFromOrdinal } from "@/lib/risk";

export interface IslandTableRow {
  id: string;
  anchor: string;
  cellCount: number;
  gridForming: string;
  servedKw: number;
  essentialKw: number;
  marginKw: number;
}

/**
 * Islands table from one tick's `islands[]`. As of the S5 round-4 API extension, `IslandRecord`
 * carries real `anchor_cell_id`/`anchor_asset_id`/`grid_forming_kw`/`served_essential_kw`/
 * `essential_demand_kw` fields directly — see the docstring on `IslandRecord` in the OpenAPI schema
 * for the three cases (`anchor_asset_id` set = a DER asset is grid-forming; unset with a nonzero
 * `grid_forming_kw` = a live transit cell ties the island to the grid; unset with a zero
 * `grid_forming_kw` = the anchor is a fallback location on an island with no power at all).
 */
export function islandsTableFromTick(tick: TickRecord | undefined): IslandTableRow[] {
  if (!tick) return [];
  return tick.islands.map((island, index) => {
    const memberIds = new Set([...island.dark_cell_ids, ...island.transit_cell_ids]);
    const gridForming = island.anchor_asset_id
      ? `${island.anchor_asset_id} · ${Math.round(island.grid_forming_kw)} kW`
      : island.grid_forming_kw > 0
        ? `${Math.round(island.grid_forming_kw)} kW (grid tie)`
        : "—";

    return {
      id: `I${index + 1}`,
      anchor: island.anchor_cell_id,
      cellCount: memberIds.size,
      gridForming,
      servedKw: island.served_essential_kw,
      essentialKw: island.essential_demand_kw,
      marginKw: island.served_essential_kw - island.essential_demand_kw,
    };
  });
}

export interface EventLogRow {
  tick: number;
  time: string;
  transition: string;
}

/** Event log from consecutive risk-state transitions across the buffered ticks (`tick.risk.state`). */
export function eventLogFromTicks(ticks: TickRecord[]): EventLogRow[] {
  const rows: EventLogRow[] = [];
  let previousState: number | undefined;
  for (const t of ticks) {
    const state = t.risk?.state;
    if (state !== undefined && previousState !== undefined && state !== previousState) {
      rows.push({
        tick: t.tick,
        time: new Date(t.timestamp).toISOString().slice(11, 16),
        transition: `${riskStateFromOrdinal(previousState)} → ${riskStateFromOrdinal(state)}`,
      });
    }
    if (state !== undefined) previousState = state;
  }
  return rows;
}
