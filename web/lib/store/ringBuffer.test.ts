import { describe, expect, it } from "vitest";
import { createRingBuffer, pushTick, getTick, latestTick, type TickRecord } from "./ringBuffer";

function tick(n: number): TickRecord {
  return {
    tick: n,
    timestamp: new Date(2026, 0, 15, 0, n * 15).toISOString(),
    temperature_c: -10,
    energised_cell_ids: [],
    forced_off_cell_ids: [],
    tier_exempt: false,
    islanding_mode: "site_local",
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
  };
}

describe("ring buffer", () => {
  it("starts empty", () => {
    const buf = createRingBuffer(3);
    expect(buf.order).toEqual([]);
    expect(latestTick(buf)).toBeUndefined();
  });

  it("stores ticks up to capacity and returns them by index", () => {
    let buf = createRingBuffer(3);
    buf = pushTick(buf, tick(0));
    buf = pushTick(buf, tick(1));
    expect(getTick(buf, 0)?.tick).toBe(0);
    expect(getTick(buf, 1)?.tick).toBe(1);
    expect(latestTick(buf)).toBe(1);
  });

  it("evicts the oldest tick once capacity is exceeded", () => {
    let buf = createRingBuffer(2);
    buf = pushTick(buf, tick(0));
    buf = pushTick(buf, tick(1));
    buf = pushTick(buf, tick(2));
    expect(getTick(buf, 0)).toBeUndefined();
    expect(getTick(buf, 1)?.tick).toBe(1);
    expect(getTick(buf, 2)?.tick).toBe(2);
    expect(buf.order).toEqual([1, 2]);
  });

  it("re-pushing an existing tick overwrites it without growing the order", () => {
    let buf = createRingBuffer(2);
    buf = pushTick(buf, tick(0));
    buf = pushTick(buf, { ...tick(0), temperature_c: -20 });
    expect(buf.order).toEqual([0]);
    expect(getTick(buf, 0)?.temperature_c).toBe(-20);
  });
});
