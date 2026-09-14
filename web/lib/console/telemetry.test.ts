import { describe, expect, it } from "vitest";
import { cellTelemetryRows, siteTelemetryRows, feederTelemetryRows, lineLoadingRows, formatLoadingPct } from "./telemetry";
import type { components } from "@/lib/api/types";
import type { TickRecord } from "@/lib/store/ringBuffer";

type PowerflowResult = components["schemas"]["PowerflowResult"];

const tick = {
  tick: 32,
  cells: [{ cell_id: "c1", tier: "T0", essential_served_kw: 100, essential_shed_kw: 0, comfort_served_kw: 20, comfort_shed_kw: 0 }],
} as unknown as TickRecord;

describe("cellTelemetryRows", () => {
  it("converts p.u. to kV using the MV (20 kV) nominal, shown as a deviation with no 'p.u.' anywhere", () => {
    const powerflow: PowerflowResult = { converged: true, bus_voltages_pu: { c1: 0.97 }, line_loadings_pct: {} };
    const rows = cellTelemetryRows("c1", tick, powerflow, true);
    expect(rows[0].value).toContain("19.4 kV");
    expect(rows[0].value).toContain("-3.0 %");
    expect(rows[0].value).not.toContain("p.u.");
    expect(rows[1].value).toMatch(/\d+ A/);
    expect(rows[2].value).toBe("50.00 Hz");
  });

  it("derives roughly 90 A for a 3 MW cell at nominal MV voltage", () => {
    const threeMwTick = {
      tick: 32,
      cells: [{ cell_id: "c1", tier: "T0", essential_served_kw: 3000, essential_shed_kw: 0, comfort_served_kw: 0, comfort_shed_kw: 0 }],
    } as unknown as TickRecord;
    const powerflow: PowerflowResult = { converged: true, bus_voltages_pu: { c1: 1.0 }, line_loadings_pct: {} };
    const rows = cellTelemetryRows("c1", threeMwTick, powerflow, true);
    expect(rows[1].value).toBe("88 A");
  });

  it("reads '—' for voltage/current when the cell has no powerflow entry", () => {
    const rows = cellTelemetryRows("unknown", tick, { converged: true, bus_voltages_pu: {}, line_loadings_pct: {} }, true);
    expect(rows[0].value).toBe("—");
    expect(rows[1].value).toBe("—");
  });

  it("flags grid-forming (no frequency model) when the cell is not grid-energised", () => {
    const rows = cellTelemetryRows("c1", tick, { converged: true, bus_voltages_pu: { c1: 1.0 }, line_loadings_pct: {} }, false);
    expect(rows[2].note).toContain("grid-forming");
  });
});

describe("siteTelemetryRows", () => {
  it("converts p.u. to kV using the LV (0.4 kV) nominal, not the cell's MV figure", () => {
    const powerflow: PowerflowResult = { converged: true, bus_voltages_pu: { c1: 0.97 }, line_loadings_pct: {} };
    const rows = siteTelemetryRows("c1", tick, powerflow, true);
    expect(rows[0].value).toContain("0.4 kV");
    expect(rows[0].value).not.toContain("p.u.");
    expect(rows[0].note).toContain("from host cell c1");
  });
});

describe("feederTelemetryRows", () => {
  it("shows both endpoint cells' voltages and an honest 'no per-edge figure' note", () => {
    const powerflow: PowerflowResult = { converged: true, bus_voltages_pu: { a: 1.0, b: 0.95 }, line_loadings_pct: {} };
    const rows = feederTelemetryRows("a", "b", powerflow);
    expect(rows[0].label).toBe("a voltage");
    expect(rows[1].label).toBe("b voltage");
    expect(rows[2].note).toMatch(/pandapower/);
  });
});

describe("lineLoadingRows", () => {
  it("sorts worst-loaded first and flags >100% as violated", () => {
    const powerflow: PowerflowResult = { converged: true, bus_voltages_pu: {}, line_loadings_pct: { "trafo-c1": 45, "mv-ring-d1-c2": 112 } };
    const rows = lineLoadingRows(powerflow);
    expect(rows[0].name).toBe("mv-ring-d1-c2");
    expect(rows[0].violated).toBe(true);
    expect(rows[1].violated).toBe(false);
  });

  it("returns [] when there is no powerflow result yet", () => {
    expect(lineLoadingRows(null)).toEqual([]);
    expect(lineLoadingRows(undefined)).toEqual([]);
  });
});

describe("formatLoadingPct", () => {
  it("formats a percentage figure to one decimal", () => {
    expect(formatLoadingPct(45.678)).toBe("45.7 %");
  });
});
