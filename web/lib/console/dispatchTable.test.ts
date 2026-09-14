import { describe, expect, it } from "vitest";
import { dispatchRowsFromTick, groupDispatchRowsByIsland, districtPowerflowRows } from "./dispatchTable";
import type { TickRecord } from "@/lib/store/ringBuffer";

const tick = {
  tick: 32,
  islands: [{ dark_cell_ids: ["c1"], transit_cell_ids: [], anchor_cell_id: "c1", grid_forming_kw: 500, served_essential_kw: 100, essential_demand_kw: 120 }],
  der: [
    { asset_id: "gen-1", cell_id: "c1", kind: "genset" },
    { asset_id: "ev-1", cell_id: "c2", kind: "ev_cluster" },
  ],
  planned_vs_applied: [
    { asset_id: "gen-1", planned_kw: 500, applied_kw: 480 },
    { asset_id: "ev-1", planned_kw: 100, applied_kw: 100 },
  ],
} as unknown as TickRecord;

describe("dispatchRowsFromTick", () => {
  it("labels an asset in an island's member cells with that island, and everything else grid-connected", () => {
    const rows = dispatchRowsFromTick(tick);
    const gen = rows.find((r) => r.assetId === "gen-1");
    const ev = rows.find((r) => r.assetId === "ev-1");
    expect(gen?.islandLabel).toBe("I1");
    expect(gen?.deltaKw).toBe(-20);
    expect(ev?.islandLabel).toBe("Grid-connected");
  });

  it("returns [] with no tick", () => {
    expect(dispatchRowsFromTick(undefined)).toEqual([]);
  });

  it("sorts by |applied| descending", () => {
    const rows = dispatchRowsFromTick(tick);
    expect(rows[0].assetId).toBe("gen-1"); // |480| > |100|
  });
});

describe("groupDispatchRowsByIsland", () => {
  it("groups by island, totals each group, and orders islands before Grid-connected", () => {
    const groups = groupDispatchRowsByIsland(dispatchRowsFromTick(tick));
    expect(groups.map((g) => g.islandLabel)).toEqual(["I1", "Grid-connected"]);
    const i1 = groups.find((g) => g.islandLabel === "I1")!;
    expect(i1.totalPlannedKw).toBe(500);
    expect(i1.totalAppliedKw).toBe(480);
    expect(i1.totalDeltaKw).toBe(-20);
  });
});

describe("districtPowerflowRows", () => {
  it("rolls up per-cell p.u. voltages to district min/max", () => {
    const cellDistrictById = new Map([
      ["c1", "d1"],
      ["c2", "d1"],
      ["c3", "d2"],
    ]);
    const rows = districtPowerflowRows({ c1: 0.95, c2: 1.02, c3: 0.89 }, cellDistrictById);
    const d1 = rows.find((r) => r.districtId === "d1");
    const d2 = rows.find((r) => r.districtId === "d2");
    expect(d1).toEqual({ districtId: "d1", minPu: 0.95, maxPu: 1.02, cellCount: 2 });
    expect(d2?.minPu).toBe(0.89);
    expect(rows[0].districtId).toBe("d2"); // sorted worst-min first
  });

  it("returns [] without powerflow data", () => {
    expect(districtPowerflowRows(undefined, new Map())).toEqual([]);
  });
});
