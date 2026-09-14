import { describe, expect, it } from "vitest";
import { summarizeControllerKpis, summariesForCompare, compareDeltaRows } from "./compareView";

describe("summarizeControllerKpis", () => {
  it("narrows the KPI blob's known fields and totals essential shed across tiers", () => {
    const kpis = {
      survival_hours_by_tier: { T0: 72, T1: 6 },
      strict_survival_hours_by_tier: { T0: 72, T1: 5 },
      essential_shed_kwh_by_tier: { T0: 0, T1: 435 },
      cost_eur: 12000,
      co2_avoided_kg: 500,
      diesel_co2_kg: 800,
    };
    const summary = summarizeControllerKpis("lumen_milp", kpis);
    expect(summary.survivalHoursByTier).toEqual({ T0: 72, T1: 6 });
    expect(summary.totalEssentialShedKwh).toBe(435);
    expect(summary.costEur).toBe(12000);
  });

  it("degrades to empty/null fields for a malformed or missing kpis blob", () => {
    const summary = summarizeControllerKpis("tallinn_line_rotation", null);
    expect(summary.survivalHoursByTier).toEqual({});
    expect(summary.costEur).toBeNull();
  });
});

describe("summariesForCompare", () => {
  it("splits results into baseline vs lumen by controller name", () => {
    const results = { tallinn_line_rotation: { cost_eur: 999 }, lumen_milp: { cost_eur: 100 } };
    const { baseline, lumen } = summariesForCompare(results, "tallinn_line_rotation");
    expect(baseline?.costEur).toBe(999);
    expect(lumen?.costEur).toBe(100);
  });

  it("returns nulls when results are not yet available", () => {
    expect(summariesForCompare(null, "tallinn_line_rotation")).toEqual({ baseline: null, lumen: null });
  });

  it("returns null for a controller missing from the results", () => {
    const { baseline } = summariesForCompare({ lumen_milp: {} }, "valencia_gensets_only");
    expect(baseline).toBeNull();
  });
});

describe("compareDeltaRows", () => {
  it("shows strict survival per tier and unserved essential side by side with the delta", () => {
    const baseline = summarizeControllerKpis("tallinn_line_rotation", {
      strict_survival_hours_by_tier: { T0D: 10, T0: 8 },
      essential_shed_kwh_by_tier: { T0D: 0, T0: 4000 },
    });
    const lumen = summarizeControllerKpis("lumen_milp", {
      strict_survival_hours_by_tier: { T0D: 10, T0: 12 },
      essential_shed_kwh_by_tier: { T0D: 0, T0: 1000 },
    });
    const rows = compareDeltaRows(baseline, lumen);
    const t0 = rows.find((r) => r.label === "Strict survival · T0")!;
    expect(t0.delta).toBe("+4 h");
    expect(t0.improved).toBe("better");
    const t0d = rows.find((r) => r.label === "Strict survival · T0D")!;
    expect(t0d.delta).toBe("+0 h");
    expect(t0d.improved).toBe("same"); // a tie must not read as a regression
    const unserved = rows.find((r) => r.label === "Unserved essential")!;
    expect(unserved.delta).toBe("-3.0 MWh");
    expect(unserved.improved).toBe("better");
  });

  it("returns [] when either summary is missing", () => {
    expect(compareDeltaRows(null, null)).toEqual([]);
  });
});
