import { describe, expect, it } from "vitest";
import { survivalRowsFromKpis } from "./deriveConsoleData";
import type { TickRecord } from "@/lib/store/ringBuffer";

function tickAt(tick: number, essentialShedKw = 0): TickRecord {
  return {
    tick,
    timestamp: new Date().toISOString(),
    temperature_c: -24,
    energised_cell_ids: [],
    forced_off_cell_ids: [],
    tier_exempt: false,
    islanding_mode: "coordinated",
    damaged_edges: [],
    islands: [],
    cells: [{ cell_id: "c1", tier: "T0D", essential_served_kw: 100 - essentialShedKw, essential_shed_kw: essentialShedKw, comfort_served_kw: 0, comfort_shed_kw: 0 }],
    der: [],
    planned_vs_applied: [],
    charger_commands: [],
    alerts: [],
    import_cap_shed_kw: 0,
    grid_import_kw: 0,
    pv_kw: 0,
  };
}

describe("survivalRowsFromKpis", () => {
  it("shows a growing lower bound while streaming and no breach has been observed yet", () => {
    const rows = survivalRowsFromKpis(null, 72, [tickAt(0), tickAt(1), tickAt(2)], false);
    const t0 = rows.find((r) => r.tier === "T0D")!;
    expect(t0.isLowerBound).toBe(true);
    expect(t0.note).toBe("≥ 1 h vs —"); // 2 * 0.25h = 0.5h, Math.round rounds .5 up to 1
    expect(t0.lumenHours).toBeCloseTo(0.5, 5);
  });

  it("shows a hard number (no lower bound) once a breach is actually observed while streaming", () => {
    const rows = survivalRowsFromKpis(null, 72, [tickAt(0), tickAt(1, 60)], false);
    const t0 = rows.find((r) => r.tier === "T0D")!;
    expect(t0.isLowerBound).toBeFalsy();
    expect(t0.note).toBe("0 h vs —"); // breach detected at tick 1 = 0.25h, Math.round rounds down to 0

  });

  it("shows '≥ horizon h' for a completed run that never breached, not a hard number", () => {
    const rows = survivalRowsFromKpis({ strict_survival_hours_by_tier: { T0D: 10 } }, 10, [], true);
    const t0 = rows.find((r) => r.tier === "T0D")!;
    expect(t0.isLowerBound).toBe(true);
    expect(t0.note).toBe("≥ 10 h vs —");
  });

  it("shows a hard number for a completed run that breached before the horizon", () => {
    const rows = survivalRowsFromKpis({ strict_survival_hours_by_tier: { T0D: 4 } }, 72, [], true);
    const t0 = rows.find((r) => r.tier === "T0D")!;
    expect(t0.isLowerBound).toBeFalsy();
    expect(t0.note).toBe("4 h vs —");
  });

  it("always reports the site-local baseline as 0 (chart renders it as '—' until S8)", () => {
    const rows = survivalRowsFromKpis(null, 72, [], false);
    expect(rows.every((r) => r.baselineHours === 0)).toBe(true);
  });
});
