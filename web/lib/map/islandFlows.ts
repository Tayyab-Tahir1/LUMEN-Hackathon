import type { components } from "@/lib/api/types";

type Cell = components["schemas"]["Cell"];
type FeederEdge = components["schemas"]["FeederEdge"];
type IslandRecord = components["schemas"]["IslandRecord"];

export interface IslandFlowSegment {
  islandIndex: number;
  a: string;
  b: string;
  widthPx: number;
  sourcePos: [number, number];
  targetPos: [number, number];
  /** Bearing a -> b in degrees (atan2 convention: 0 = east, 90 = north), for the arrowhead icon. */
  angleDeg: number;
}

const FLOW_WIDTH_FLOOR_PX = 1;
const FLOW_WIDTH_CEIL_PX = 6;
// kW per pixel of width beyond the floor — tuned so a typical single-cell essential load (low
// hundreds of kW) reads clearly without every tie maxing out at the ceiling.
const FLOW_WIDTH_SCALE_KW = 400;

export function edgeKey(a: string, b: string): string {
  return a < b ? `${a}|${b}` : `${b}|${a}`;
}

export function damagedEdgeKeySet(damagedEdges: string[][]): Set<string> {
  return new Set(damagedEdges.filter((pair) => pair.length === 2).map(([a, b]) => edgeKey(a, b)));
}

/**
 * Directed, anchor-outward feeder ties for ONE island (S5 round-3 item 2: "only edges inside an
 * island from the anchor outward, width by kW, arrowheads"). Built as a real BFS spanning tree over
 * the island's own internal, undamaged feeder edges — not a synthetic anchor-to-every-member star
 * like the design-board prototype's `build_real_map` (which doesn't consult the real feeder graph at
 * all). `tick.damaged_edges` is the live per-tick signal for "usable this tick"; `FeederEdge.energised`
 * is a static baseline flag from the city snapshot (always true at load time — see
 * `domain/cells.py`'s docstring) and was the S5 round-2 bug's dead filter, not live outage state.
 *
 * No per-edge flow kW is exposed by the API (`FeederEdge.cap_kw` is a static line rating, not a live
 * flow) — `widthPx` uses the target cell's own essential kW (served + shed) as a documented proxy for
 * "how much this tie is carrying": exact for a leaf tie, an undercount for a tie nearer the anchor
 * that also carries downstream cells' demand. A full subtree-sum width was judged not worth the added
 * complexity for this round; noted in the fix-round report as an approximation, not real telemetry.
 *
 * Anchor: `IslandRecord.anchor_cell_id` (live as of the S5 round-4 API extension) unless it's somehow
 * not a member of this island's own dark/transit set, in which case the lexicographically-first dark
 * cell is used as a defensive fallback rather than dropping the island's flows entirely.
 */
export function islandFlowSegments(
  island: IslandRecord,
  islandIndex: number,
  edges: FeederEdge[],
  damagedEdgeKeys: Set<string>,
  cellsById: Map<string, Cell>,
  essentialKwByCell: Map<string, number>,
): IslandFlowSegment[] {
  const members = new Set([...island.dark_cell_ids, ...island.transit_cell_ids]);
  if (members.size === 0) return [];

  const adjacency = new Map<string, string[]>();
  for (const e of edges) {
    if (e.a === e.b || !members.has(e.a) || !members.has(e.b)) continue;
    if (damagedEdgeKeys.has(edgeKey(e.a, e.b))) continue;
    if (!cellsById.has(e.a) || !cellsById.has(e.b)) continue;
    (adjacency.get(e.a) ?? adjacency.set(e.a, []).get(e.a)!).push(e.b);
    (adjacency.get(e.b) ?? adjacency.set(e.b, []).get(e.b)!).push(e.a);
  }

  const sortedDark = [...island.dark_cell_ids].sort();
  const anchor = members.has(island.anchor_cell_id) ? island.anchor_cell_id : sortedDark[0];
  if (!anchor || !cellsById.has(anchor)) return [];

  const visited = new Set([anchor]);
  const queue = [anchor];
  const segments: IslandFlowSegment[] = [];
  while (queue.length) {
    const current = queue.shift()!;
    for (const next of adjacency.get(current) ?? []) {
      if (visited.has(next)) continue;
      visited.add(next);
      queue.push(next);

      const a = cellsById.get(current)!;
      const b = cellsById.get(next)!;
      const sourcePos: [number, number] = [a.centroid_lon, a.centroid_lat];
      const targetPos: [number, number] = [b.centroid_lon, b.centroid_lat];
      const angleDeg = (Math.atan2(targetPos[1] - sourcePos[1], targetPos[0] - sourcePos[0]) * 180) / Math.PI;
      const kw = essentialKwByCell.get(next) ?? 0;
      const widthPx = Math.max(FLOW_WIDTH_FLOOR_PX, Math.min(FLOW_WIDTH_CEIL_PX, FLOW_WIDTH_FLOOR_PX + kw / FLOW_WIDTH_SCALE_KW));

      segments.push({ islandIndex, a: current, b: next, widthPx, sourcePos, targetPos, angleDeg });
    }
  }
  return segments;
}

/** All islands' flow segments, flattened, for the LineLayer + arrowhead IconLayer. */
export function allIslandFlowSegments(
  islands: IslandRecord[],
  edges: FeederEdge[],
  damagedEdges: string[][],
  cellsById: Map<string, Cell>,
  essentialKwByCell: Map<string, number>,
): IslandFlowSegment[] {
  const damagedEdgeKeys = damagedEdgeKeySet(damagedEdges);
  return islands.flatMap((island, index) =>
    islandFlowSegments(island, index, edges, damagedEdgeKeys, cellsById, essentialKwByCell),
  );
}
