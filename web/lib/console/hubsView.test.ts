import { describe, expect, it } from "vitest";
import { hubAssignmentRows, poweredHubCount, totalCommittedKw } from "./hubsView";
import { HUBS_FIXTURE } from "@/lib/api/fixtures/s8/hubs";

describe("hubAssignmentRows", () => {
  it("maps each hub to a row with vehicle count, kW/kWh committed and queue length", () => {
    const rows = hubAssignmentRows(HUBS_FIXTURE.hubs);
    expect(rows).toHaveLength(HUBS_FIXTURE.hubs.length);
    const kesklinna = rows.find((r) => r.hubId === "hub-kesklinna-resilience-1");
    expect(kesklinna).toEqual({
      hubId: "hub-kesklinna-resilience-1",
      name: "Kesklinna Resilience Centre",
      tier: "T0D",
      powered: true,
      vehiclesAssigned: 2,
      kwCommitted: 14.0,
      kwhCommitted: 25.0,
      queueLength: 0,
    });
  });

  it("counts a queued hub's queue length correctly", () => {
    const rows = hubAssignmentRows(HUBS_FIXTURE.hubs);
    const lasnamae = rows.find((r) => r.hubId === "hub-lasnamae-school-4");
    expect(lasnamae?.queueLength).toBe(2);
    expect(lasnamae?.vehiclesAssigned).toBe(1);
    expect(lasnamae?.powered).toBe(false);
  });

  it("returns an empty array for no hubs", () => {
    expect(hubAssignmentRows([])).toEqual([]);
  });
});

describe("totalCommittedKw", () => {
  it("sums kw_committed across every hub", () => {
    expect(totalCommittedKw(HUBS_FIXTURE.hubs)).toBeCloseTo(14.0 + 7.0 + 0 + 0 + 21.0, 5);
  });

  it("returns 0 for no hubs", () => {
    expect(totalCommittedKw([])).toBe(0);
  });
});

describe("poweredHubCount", () => {
  it("counts hubs currently powered", () => {
    expect(poweredHubCount(HUBS_FIXTURE.hubs)).toBe(2);
  });

  it("returns 0 for no hubs", () => {
    expect(poweredHubCount([])).toBe(0);
  });
});
