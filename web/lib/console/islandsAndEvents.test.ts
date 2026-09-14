import { describe, expect, it } from "vitest";
import { islandsTableFromTick, eventLogFromTicks } from "./islandsAndEvents";
import type { TickRecord } from "@/lib/store/ringBuffer";

function baseTick(overrides: Partial<TickRecord> = {}): TickRecord {
  return {
    tick: 0,
    timestamp: "2026-01-15T08:00:00Z",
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

describe("islandsTableFromTick", () => {
  it("reads anchor/grid-forming/served/essential straight off IslandRecord (S5 round-4 API extension)", () => {
    const tick = baseTick({
      islands: [
        {
          dark_cell_ids: ["c11"],
          transit_cell_ids: ["c14"],
          anchor_cell_id: "c11",
          anchor_district_id: "d1",
          anchor_asset_id: "big-genset",
          grid_forming_kw: 180,
          served_essential_kw: 150,
          essential_demand_kw: 160,
        },
      ],
    });
    const [island] = islandsTableFromTick(tick);
    expect(island.id).toBe("I1");
    expect(island.anchor).toBe("c11");
    expect(island.cellCount).toBe(2);
    expect(island.servedKw).toBe(150);
    expect(island.essentialKw).toBe(160);
    expect(island.marginKw).toBe(-10);
    expect(island.gridForming).toBe("big-genset · 180 kW");
  });

  it("labels a grid-tie anchor (no DER asset forming it) distinctly from a fully unserved island", () => {
    const tick = baseTick({
      islands: [
        {
          dark_cell_ids: ["c11"],
          transit_cell_ids: ["c14"],
          anchor_cell_id: "c14",
          anchor_district_id: "d1",
          anchor_asset_id: null,
          grid_forming_kw: 60,
          served_essential_kw: 60,
          essential_demand_kw: 60,
        },
        {
          dark_cell_ids: ["c20"],
          transit_cell_ids: [],
          anchor_cell_id: "c20",
          anchor_district_id: "d1",
          anchor_asset_id: null,
          grid_forming_kw: 0,
          served_essential_kw: 0,
          essential_demand_kw: 40,
        },
      ],
    });
    const [tied, dark] = islandsTableFromTick(tick);
    expect(tied.gridForming).toBe("60 kW (grid tie)");
    expect(dark.gridForming).toBe("—");
  });

  it("returns an empty table when there is no tick yet", () => {
    expect(islandsTableFromTick(undefined)).toEqual([]);
  });
});

describe("eventLogFromTicks", () => {
  it("emits a row only when risk.state actually changes between consecutive ticks", () => {
    const ticks = [
      baseTick({ tick: 0, timestamp: "2026-01-15T00:00:00Z", risk: { state: 0 } }),
      baseTick({ tick: 1, timestamp: "2026-01-15T00:15:00Z", risk: { state: 0 } }),
      baseTick({ tick: 2, timestamp: "2026-01-15T00:30:00Z", risk: { state: 1 } }),
      baseTick({ tick: 3, timestamp: "2026-01-15T00:45:00Z", risk: { state: 4 } }),
    ];
    const rows = eventLogFromTicks(ticks);
    expect(rows).toHaveLength(2);
    expect(rows[0]).toMatchObject({ tick: 2, transition: "normal → watch" });
    expect(rows[1]).toMatchObject({ tick: 3, transition: "watch → emergency" });
  });

  it("returns no rows for a flat risk state", () => {
    const ticks = [baseTick({ risk: { state: 0 } }), baseTick({ tick: 1, risk: { state: 0 } })];
    expect(eventLogFromTicks(ticks)).toEqual([]);
  });
});
