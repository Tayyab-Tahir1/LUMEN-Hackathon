import { describe, expect, it } from "vitest";
import { islandPathToCell } from "./islandPath";
import type { components } from "@/lib/api/types";

type Cell = components["schemas"]["Cell"];
type IslandRecord = components["schemas"]["IslandRecord"];

function cell(id: string, lon: number, lat: number): Cell {
  return { id, district_id: "d1", group_id: "1.1", polygon: {}, centroid_lon: lon, centroid_lat: lat, population_estimate: 100, breaker_closed: true, energised: false };
}

const cellsById = new Map([
  ["anchor", cell("anchor", 24.7, 59.4)],
  ["mid", cell("mid", 24.71, 59.4)],
  ["leaf", cell("leaf", 24.72, 59.4)],
]);

const island: IslandRecord = {
  dark_cell_ids: ["anchor", "mid", "leaf"],
  transit_cell_ids: [],
  anchor_cell_id: "anchor",
  anchor_district_id: "d1",
  anchor_asset_id: "genset-1",
  grid_forming_kw: 500,
  served_essential_kw: 300,
  essential_demand_kw: 350,
};

const edges = [
  { a: "anchor", b: "mid", cap_kw: 1000, energised: true },
  { a: "mid", b: "leaf", cap_kw: 1000, energised: true },
];

describe("islandPathToCell", () => {
  it("reconstructs the anchor -> leaf path and reports island headroom", () => {
    const result = islandPathToCell("leaf", [island], edges, [], cellsById);
    expect(result?.path).toEqual(["anchor", "mid", "leaf"]);
    expect(result?.headroomKw).toBe(-50);
  });

  it("returns a single-element path for the anchor itself", () => {
    const result = islandPathToCell("anchor", [island], edges, [], cellsById);
    expect(result?.path).toEqual(["anchor"]);
  });

  it("returns null for a cell not in any island", () => {
    expect(islandPathToCell("nowhere", [island], edges, [], cellsById)).toBeNull();
  });
});
