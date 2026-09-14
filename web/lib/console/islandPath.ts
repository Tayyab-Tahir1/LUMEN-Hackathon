import type { components } from "@/lib/api/types";
import { islandFlowSegments, damagedEdgeKeySet } from "@/lib/map/islandFlows";

type Cell = components["schemas"]["Cell"];
type FeederEdge = components["schemas"]["FeederEdge"];
type IslandRecord = components["schemas"]["IslandRecord"];

export interface IslandPathResult {
  islandId: string;
  path: string[]; // anchor -> ... -> cellId
  servedKw: number;
  essentialKw: number;
  headroomKw: number;
}

/**
 * Power-flow drawer tab content for one cell: the anchor-outward path that reaches it (reusing the
 * same BFS spanning tree the map's feeder-flow arrows are drawn from — `lib/map/islandFlows.ts` — so
 * the drawer and the map never disagree about which tie feeds which cell) plus the island's overall
 * served-vs-essential headroom. Returns `null` for a cell that isn't a member of any island this tick
 * (grid-connected, or a tick with no coordinated dispatch at all).
 */
export function islandPathToCell(
  cellId: string,
  islands: IslandRecord[],
  edges: FeederEdge[],
  damagedEdges: string[][],
  cellsById: Map<string, Cell>,
): IslandPathResult | null {
  const damagedKeys = damagedEdgeKeySet(damagedEdges);

  for (let i = 0; i < islands.length; i++) {
    const island = islands[i];
    const members = new Set([...island.dark_cell_ids, ...island.transit_cell_ids]);
    if (!members.has(cellId) && island.anchor_cell_id !== cellId) continue;

    const segments = islandFlowSegments(island, i, edges, damagedKeys, cellsById, new Map());
    const parent = new Map<string, string>();
    for (const seg of segments) parent.set(seg.b, seg.a);

    const anchor = members.has(island.anchor_cell_id) ? island.anchor_cell_id : [...island.dark_cell_ids].sort()[0];
    if (!anchor) return null;

    const path = [cellId];
    let current = cellId;
    const guard = new Set([cellId]);
    while (current !== anchor) {
      const prev = parent.get(current);
      if (!prev || guard.has(prev)) break; // no path found (isolated member) or a cycle guard trip
      path.unshift(prev);
      guard.add(prev);
      current = prev;
    }

    return {
      islandId: `I${i + 1}`,
      path,
      servedKw: island.served_essential_kw,
      essentialKw: island.essential_demand_kw,
      headroomKw: island.served_essential_kw - island.essential_demand_kw,
    };
  }
  return null;
}
