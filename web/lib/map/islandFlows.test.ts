import { describe, expect, it } from "vitest";
import { islandFlowSegments, damagedEdgeKeySet, allIslandFlowSegments } from "./islandFlows";
import type { components } from "@/lib/api/types";

type Cell = components["schemas"]["Cell"];
type IslandRecord = components["schemas"]["IslandRecord"];

function cell(id: string, lon: number, lat: number): [string, Cell] {
  return [
    id,
    {
      id,
      district_id: "d1",
      group_id: "1.1",
      polygon: {},
      centroid_lon: lon,
      centroid_lat: lat,
      population_estimate: 100,
      breaker_closed: true,
      energised: false,
    },
  ];
}

const cellsById = new Map([cell("c1", 24.7, 59.4), cell("c2", 24.71, 59.4), cell("c3", 24.72, 59.4)]);

function island(dark: string[], transit: string[], anchorCellId?: string): IslandRecord {
  return {
    dark_cell_ids: dark,
    transit_cell_ids: transit,
    anchor_cell_id: anchorCellId ?? dark[0] ?? transit[0] ?? "",
    anchor_district_id: "d1",
    grid_forming_kw: 0,
    served_essential_kw: 0,
    essential_demand_kw: 0,
  };
}

describe("islandFlowSegments", () => {
  it("builds a BFS tree from IslandRecord.anchor_cell_id outward over undamaged island-internal edges", () => {
    const edges = [{ a: "c1", b: "c2", cap_kw: 500, energised: true }];
    const segments = islandFlowSegments(island(["c1", "c2"], []), 0, edges, new Set(), cellsById, new Map([["c2", 100]]));
    expect(segments).toHaveLength(1);
    expect(segments[0].a).toBe("c1");
    expect(segments[0].b).toBe("c2");
  });

  it("drops an edge listed in this tick's damaged_edges even though it connects two island members", () => {
    const edges = [{ a: "c1", b: "c2", cap_kw: 500, energised: true }];
    const damaged = damagedEdgeKeySet([["c1", "c2"]]);
    const segments = islandFlowSegments(island(["c1", "c2"], []), 0, edges, damaged, cellsById, new Map());
    expect(segments).toHaveLength(0);
  });

  it("ignores an edge with an endpoint outside the island's member set", () => {
    const edges = [{ a: "c1", b: "c3", cap_kw: 500, energised: true }]; // c3 not a member
    const segments = islandFlowSegments(island(["c1"], []), 0, edges, new Set(), cellsById, new Map());
    expect(segments).toHaveLength(0);
  });

  it("scales width by the target cell's essential kW, clamped to [1, 6] px", () => {
    const edges = [{ a: "c1", b: "c2", cap_kw: 500, energised: true }];
    const segments = islandFlowSegments(island(["c1", "c2"], []), 0, edges, new Set(), cellsById, new Map([["c2", 800]]));
    expect(segments[0].widthPx).toBeCloseTo(1 + 800 / 400, 5);
  });

  it("roots the tree at the real anchor_cell_id, not just the lexicographically-first dark cell", () => {
    const edges = [
      { a: "c1", b: "c2", cap_kw: 500, energised: true },
      { a: "c2", b: "c1", cap_kw: 500, energised: true },
    ];
    const segments = islandFlowSegments(island(["c1", "c2"], [], "c2"), 0, edges, new Set(), cellsById, new Map());
    expect(segments[0].a).toBe("c2");
    expect(segments[0].b).toBe("c1");
  });

  it("falls back to the first dark cell if anchor_cell_id is somehow not a member", () => {
    const edges = [{ a: "c1", b: "c2", cap_kw: 500, energised: true }];
    const segments = islandFlowSegments(island(["c1", "c2"], [], "not-a-member"), 0, edges, new Set(), cellsById, new Map());
    expect(segments[0].a).toBe("c1");
  });
});

describe("allIslandFlowSegments", () => {
  it("flattens segments across islands and tags each with its island index", () => {
    const islands = [island(["c1", "c2"], []), island(["c3"], [])];
    const edges = [{ a: "c1", b: "c2", cap_kw: 500, energised: true }];
    const segments = allIslandFlowSegments(islands, edges, [], cellsById, new Map());
    expect(segments).toHaveLength(1);
    expect(segments[0].islandIndex).toBe(0);
  });

  it("never draws a segment whose endpoints belong to two different islands — S5 final round item 1's invariant", () => {
    // c2 is a member of BOTH islands' adjacency graphs below (dark in island 0, transit in island 1);
    // the c2-c3 edge must only ever surface under island 1, and c1-c2 only under island 0 — a segment
    // is never built from a cell pulled in from a DIFFERENT island's member set.
    const islands = [island(["c1", "c2"], []), island(["c3"], ["c2"])];
    const edges = [
      { a: "c1", b: "c2", cap_kw: 500, energised: true },
      { a: "c2", b: "c3", cap_kw: 500, energised: true },
    ];
    const segments = allIslandFlowSegments(islands, edges, [], cellsById, new Map());
    const memberSets = islands.map((isl) => new Set([...isl.dark_cell_ids, ...isl.transit_cell_ids]));
    for (const s of segments) {
      const members = memberSets[s.islandIndex];
      expect(members.has(s.a)).toBe(true);
      expect(members.has(s.b)).toBe(true);
    }
  });
});
