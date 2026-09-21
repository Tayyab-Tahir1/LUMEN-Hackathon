import { describe, expect, it } from "vitest";
import {
  cellStateSelector,
  fleetStripSelector,
  gensetFleetSelector,
  essentialServedSelector,
  survivalHoursFromBufferedTicks,
  capacityRunwaySelector,
  v2gFlexibilityKwSelector,
} from "./selectors";
import type { TickRecord } from "./ringBuffer";
import type { components } from "@/lib/api/types";

type IslandRecord = components["schemas"]["IslandRecord"];

/** cellStateSelector only reads dark_cell_ids/transit_cell_ids — the round-4 anchor/grid-forming/
 * served/essential fields are irrelevant here, just present to satisfy the type. */
function island(dark: string[], transit: string[]): IslandRecord {
  return { dark_cell_ids: dark, transit_cell_ids: transit, anchor_cell_id: dark[0] ?? transit[0] ?? "", anchor_district_id: "d1", grid_forming_kw: 0, served_essential_kw: 0, essential_demand_kw: 0 };
}

function baseTick(overrides: Partial<TickRecord> = {}): TickRecord {
  return {
    tick: 32,
    timestamp: new Date().toISOString(),
    temperature_c: -24,
    energised_cell_ids: [],
    forced_off_cell_ids: [],
    tier_exempt: false,
    islanding_mode: "coordinated",
    damaged_edges: [],
    islands: [],
    cells: [],
    der: [],
    planned_vs_applied: [],
    charger_commands: [],
    alerts: [],
    import_cap_shed_kw: 0,
    grid_import_kw: 0,
    pv_kw: 0,
    ...overrides,
  };
}

describe("cellStateSelector", () => {
  it("returns an empty map when there is no tick yet", () => {
    expect(cellStateSelector(undefined)).toEqual({});
  });

  it("gives plain energised cells no entry — the caller falls back to 'dark'", () => {
    const state = cellStateSelector(baseTick({ energised_cell_ids: ["a"] }));
    expect(state.a).toBeUndefined();
  });

  it("classifies forced-off cells as rotation-on", () => {
    const state = cellStateSelector(baseTick({ forced_off_cell_ids: ["b"] }));
    expect(state.b).toBe("forced_off");
  });

  it("classifies an island's dark member cell as islanded when its essential demand is fully served", () => {
    const state = cellStateSelector(
      baseTick({
        islands: [island(["c11"], ["c14"])],
        cells: [{ cell_id: "c11", tier: "T1", essential_served_kw: 40, essential_shed_kw: 0, comfort_served_kw: 0, comfort_shed_kw: 0 }],
      }),
    );
    expect(state.c11).toBe("islanded");
  });

  it("dims (not blanks) a dark island member whose essential demand is still being shed (insufficient DER)", () => {
    const state = cellStateSelector(
      baseTick({
        islands: [island(["c11"], [])],
        cells: [{ cell_id: "c11", tier: "T1", essential_served_kw: 10, essential_shed_kw: 30, comfort_served_kw: 0, comfort_shed_kw: 0 }],
      }),
    );
    expect(state.c11).toBe("islanded_partial");
  });

  it("paints transit (energised passthrough) cells the same island green as dark members — S5 final round item 1: the fill must cover the same dark ∪ transit member set islandFlows.ts already draws ties across, or the fill and the flow lines visibly contradict each other", () => {
    const state = cellStateSelector(
      baseTick({
        energised_cell_ids: ["c14"],
        islands: [island(["c11"], ["c14"])],
        cells: [{ cell_id: "c11", tier: "T1", essential_served_kw: 40, essential_shed_kw: 0, comfort_served_kw: 0, comfort_shed_kw: 0 }],
      }),
    );
    // c14 has no cells[] entry of its own — essential_shed defaults to 0 (fully "served").
    expect(state.c14).toBe("islanded");
  });

  it("does not let a whole-cell rotation cut override a fully-served island cell of the same id", () => {
    const state = cellStateSelector(
      baseTick({
        forced_off_cell_ids: ["c11"],
        islands: [island(["c11"], [])],
        cells: [{ cell_id: "c11", tier: "T1", essential_served_kw: 40, essential_shed_kw: 0, comfort_served_kw: 0, comfort_shed_kw: 0 }],
      }),
    );
    expect(state.c11).toBe("islanded");
  });
});

function derInventory(rows: components["schemas"]["DerAssetRow"][]): components["schemas"]["DerInventoryResponse"] {
  return {
    city_id: "tallinn",
    scenario_id: "tallinn_coldsnap",
    ders: rows,
    summary: { by_fleet_type: [], battery_capacity_kwh: 0, battery_power_kw: 0, genset_power_kw: 0, genset_count: 0, pv_capacity_kwp: 0 },
  };
}

describe("fleetStripSelector", () => {
  it("returns zeros/null when there is no tick yet", () => {
    expect(fleetStripSelector(undefined)).toEqual({
      enrolled: null,
      pluggedIn: null,
      v2gAvailable: null,
      v2gAvailableKwh: null,
      discharging: 0,
      dischargingKw: 0,
      busesAtDepot: null,
    });
  });

  it("counts only ev_cluster DER and sums discharging kW, with enrolled/pluggedIn/buses null without a ders inventory", () => {
    const tick = baseTick({
      der: [
        { asset_id: "ev1", cell_id: "c1", kind: "ev_cluster", availability: 0.8, produced_kw: 120, charged_kw: 0 },
        { asset_id: "ev2", cell_id: "c2", kind: "ev_cluster", availability: 0, produced_kw: 0, charged_kw: 40 },
        { asset_id: "g1", cell_id: "c3", kind: "genset", produced_kw: 500, charged_kw: 0 },
      ],
    });
    const row = fleetStripSelector(tick);
    expect(row.discharging).toBe(1);
    expect(row.dischargingKw).toBe(120);
    expect(row.enrolled).toBeNull();
    expect(row.pluggedIn).toBeNull();
    expect(row.v2gAvailable).toBeNull();
    expect(row.busesAtDepot).toBeNull();
  });

  it("computes v2gAvailable as VEHICLES (n_vehicles × availability × v2g_share), not cluster rows — S5 final round item 3", () => {
    const tick = baseTick({
      der: [{ asset_id: "ev1", cell_id: "c1", kind: "ev_cluster", availability: 0.5, soc: 0.6, produced_kw: 0, charged_kw: 0 }],
    });
    const ders = derInventory([
      { asset_id: "ev1", cell_id: "c1", kind: "ev_cluster", fleet_type: "private", n_vehicles: 200, v2g_share: 0.4 },
    ]);
    const row = fleetStripSelector(tick, ders);
    // 200 vehicles × 0.5 availability × 0.4 v2g_share = 40 — nowhere near a bare cluster-row count of 1.
    expect(row.v2gAvailable).toBeCloseTo(40, 5);
  });

  it("computes enrolled/pluggedIn/v2gAvailableKwh/busesAtDepot from the DER inventory joined on asset_id", () => {
    const tick = baseTick({
      der: [
        { asset_id: "ev1", cell_id: "c1", kind: "ev_cluster", availability: 0.8, soc: 0.6, produced_kw: 0, charged_kw: 0 },
        { asset_id: "bus1", cell_id: "c2", kind: "ev_cluster", availability: 0.5, soc: 0.5, produced_kw: 0, charged_kw: 0 },
      ],
    });
    const ders = derInventory([
      { asset_id: "ev1", cell_id: "c1", kind: "ev_cluster", fleet_type: "private", n_vehicles: 100, v2g_pool_kwh: 500 },
      { asset_id: "bus1", cell_id: "c2", kind: "ev_cluster", fleet_type: "bus", n_vehicles: 10, v2g_pool_kwh: 200 },
    ]);
    const row = fleetStripSelector(tick, ders);
    expect(row.enrolled).toBe(110);
    expect(row.pluggedIn).toBeCloseTo(100 * 0.8 + 10 * 0.5, 5);
    expect(row.v2gAvailableKwh).toBeCloseTo(0.6 * 500 + 0.5 * 200, 5);
    expect(row.busesAtDepot).toBeCloseTo(10 * 0.5, 5);
  });

  it("still reports enrolled (a static inventory sum) before the first tick has streamed in", () => {
    const ders = derInventory([
      { asset_id: "ev1", cell_id: "c1", kind: "ev_cluster", fleet_type: "private", n_vehicles: 100 },
      { asset_id: "bus1", cell_id: "c2", kind: "ev_cluster", fleet_type: "bus", n_vehicles: 10 },
    ]);
    const row = fleetStripSelector(undefined, ders);
    expect(row.enrolled).toBe(110);
    // These need a live tick's availability/soc, so they correctly stay null without one.
    expect(row.pluggedIn).toBeNull();
    expect(row.v2gAvailable).toBeNull();
    expect(row.v2gAvailableKwh).toBeNull();
    expect(row.busesAtDepot).toBeNull();
  });
});

describe("gensetFleetSelector", () => {
  it("counts only running gensets and computes fuel-hours median/min", () => {
    const tick = baseTick({
      der: [
        { asset_id: "g1", cell_id: "c1", kind: "genset", genset_on: true, genset_level_kw: 100, fuel_kwh: 800, produced_kw: 100, charged_kw: 0 },
        { asset_id: "g2", cell_id: "c2", kind: "genset", genset_on: true, genset_level_kw: 50, fuel_kwh: 100, produced_kw: 50, charged_kw: 0 },
        { asset_id: "g3", cell_id: "c3", kind: "genset", genset_on: false, genset_level_kw: 0, produced_kw: 0, charged_kw: 0 },
      ],
    });
    const row = gensetFleetSelector(tick);
    expect(row.onCount).toBe(2);
    expect(row.onKw).toBe(150);
    expect(row.fuelMinHours).toBeCloseTo(2, 5); // g2: 100/50
    expect(row.fuelMedianHours).toBeCloseTo(8, 5); // g1: 800/100 (upper-middle of a 2-element sample)
  });

  it("returns nulls when there are no running gensets", () => {
    expect(gensetFleetSelector(baseTick()).fuelMedianHours).toBeNull();
  });

  it("clamps a near-zero-divisor blowup to the asset's own rated fuel_hours from the inventory — S5 final round item 2", () => {
    const tick = baseTick({
      der: [{ asset_id: "g1", cell_id: "c1", kind: "genset", genset_on: true, genset_level_kw: 0.0001, fuel_kwh: 800, produced_kw: 0.0001, charged_kw: 0 }],
    });
    const ders = derInventory([{ asset_id: "g1", cell_id: "c1", kind: "genset", power_kw: 100, fuel_hours: 24 }]);
    const row = gensetFleetSelector(tick, ders);
    // 800 / 0.0001 = 8,000,000h raw — clamped down to the tank's real 24h rating, not left astronomical.
    expect(row.fuelMinHours).toBe(24);
    expect(row.fuelMedianHours).toBe(24);
  });
});

describe("essentialServedSelector", () => {
  it("sums served and total (served + shed) essential kW across cells", () => {
    const tick = baseTick({
      cells: [
        { cell_id: "c1", tier: "T0", essential_served_kw: 100, essential_shed_kw: 20, comfort_served_kw: 0, comfort_shed_kw: 0 },
        { cell_id: "c2", tier: "T1", essential_served_kw: 50, essential_shed_kw: 0, comfort_served_kw: 0, comfort_shed_kw: 0 },
      ],
    });
    const row = essentialServedSelector(tick);
    expect(row.servedKw).toBe(150);
    expect(row.totalKw).toBe(170);
  });
});

describe("capacityRunwaySelector", () => {
  it("returns 0 available without a ders inventory — the chart's own empty state, not a stale produced_kw sum", () => {
    const ticks = [baseTick({ tick: 4, der: [{ asset_id: "ev1", cell_id: "c1", kind: "ev_cluster", produced_kw: 50, charged_kw: 0 }] })];
    expect(capacityRunwaySelector(ticks).map((p) => p.totalAvailableKw)).toEqual([0]);
  });

  it("sums DISPATCHABLE power (rated power_kw), not current discharge — S5 final round item 4", () => {
    // Nothing is actively discharging this tick (produced_kw: 0 everywhere) — the old formula would
    // report 0 MW available even though the whole fleet sits idle, charged and ready to dispatch.
    const tick = baseTick({
      tick: 4,
      der: [
        { asset_id: "ev1", cell_id: "c1", kind: "ev_cluster", availability: 0.8, soc: 0.6, produced_kw: 0, charged_kw: 0 },
        { asset_id: "b1", cell_id: "c2", kind: "battery", soc: 0.5, produced_kw: 0, charged_kw: 0 },
        { asset_id: "g1", cell_id: "c3", kind: "genset", genset_on: false, produced_kw: 0, charged_kw: 0 },
      ],
    });
    const ders = derInventory([
      { asset_id: "ev1", cell_id: "c1", kind: "ev_cluster", fleet_type: "private", power_kw: 1000 },
      { asset_id: "b1", cell_id: "c2", kind: "battery", power_kw: 200 },
      { asset_id: "g1", cell_id: "c3", kind: "genset", power_kw: 300, fuel_hours: 10 },
    ]);
    const [point] = capacityRunwaySelector([tick], ders);
    // ev: 1000 * 0.8 = 800 (soc 0.6 clears the private 0.3 reserve floor); battery: full 200 (soc 0.5
    // clears the 0.05 empty floor); genset: full 300 (off but fuelled, so still "available" to start).
    expect(point.totalAvailableKw).toBeCloseTo(1300, 5);
  });

  it("zeroes an EV cluster below its fleet-type's owner-reserve SoC floor", () => {
    const tick = baseTick({
      tick: 4,
      der: [{ asset_id: "ev1", cell_id: "c1", kind: "ev_cluster", availability: 1, soc: 0.1, produced_kw: 0, charged_kw: 0 }],
    });
    const ders = derInventory([{ asset_id: "ev1", cell_id: "c1", kind: "ev_cluster", fleet_type: "private", power_kw: 1000 }]);
    // soc 0.1 is below the private fleet's 0.3 reserve floor.
    expect(capacityRunwaySelector([tick], ders)[0].totalAvailableKw).toBe(0);
  });

  it("zeroes a genset with no fuel left, even though it's rated for real power", () => {
    const tick = baseTick({ tick: 4, der: [{ asset_id: "g1", cell_id: "c1", kind: "genset", genset_on: false, produced_kw: 0, charged_kw: 0 }] });
    const ders = derInventory([{ asset_id: "g1", cell_id: "c1", kind: "genset", power_kw: 300, fuel_hours: 0 }]);
    expect(capacityRunwaySelector([tick], ders)[0].totalAvailableKw).toBe(0);
  });
});

describe("survivalHoursFromBufferedTicks", () => {
  it("records the first tick where a tier's shed exceeds max(1% demand, 5kW), as hours", () => {
    const ticks: TickRecord[] = [0, 1, 2, 3].map((n) =>
      baseTick({
        tick: n,
        cells: [
          {
            cell_id: "c1",
            tier: "T0",
            essential_served_kw: n < 2 ? 1000 : 400,
            essential_shed_kw: n < 2 ? 0 : 600,
            comfort_served_kw: 0,
            comfort_shed_kw: 0,
          },
        ],
      }),
    );
    const result = survivalHoursFromBufferedTicks(ticks);
    expect(result.T0).toBeCloseTo(2 * 0.25, 5);
  });

  it("does not flag a tier whose shed stays within the noise floor", () => {
    const ticks: TickRecord[] = [
      baseTick({
        tick: 0,
        cells: [{ cell_id: "c1", tier: "T2", essential_served_kw: 995, essential_shed_kw: 5, comfort_served_kw: 0, comfort_shed_kw: 0 }],
      }),
    ];
    expect(survivalHoursFromBufferedTicks(ticks).T2).toBeUndefined();
  });
});

describe("v2gFlexibilityKwSelector", () => {
  it("returns null until the DER inventory has loaded", () => {
    expect(v2gFlexibilityKwSelector(undefined)).toBeNull();
  });

  it("sums power_kw x v2g_share across every ev_cluster row, ignoring batteries/gensets", () => {
    const ders = derInventory([
      { asset_id: "ev1", cell_id: "c1", kind: "ev_cluster", power_kw: 10_000, v2g_share: 1 },
      { asset_id: "ev2", cell_id: "c2", kind: "ev_cluster", power_kw: 20_000, v2g_share: 0.5 },
      { asset_id: "g1", cell_id: "c1", kind: "genset", power_kw: 500 },
      { asset_id: "b1", cell_id: "c1", kind: "battery", power_kw: 200 },
    ]);
    // 10,000 x 1 + 20,000 x 0.5 = 20,000 kW -- gensets/batteries contribute nothing.
    expect(v2gFlexibilityKwSelector(ders)).toBe(20_000);
  });

  it("differs per city, catching the old hardcoded '21.4 MW' regressing to the same figure everywhere", () => {
    const small = derInventory([{ asset_id: "ev1", cell_id: "c1", kind: "ev_cluster", power_kw: 1_000, v2g_share: 1 }]);
    const large = derInventory([{ asset_id: "ev1", cell_id: "c1", kind: "ev_cluster", power_kw: 50_000, v2g_share: 1 }]);
    expect(v2gFlexibilityKwSelector(small)).not.toBe(v2gFlexibilityKwSelector(large));
  });
});
