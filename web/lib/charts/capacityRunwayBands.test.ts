import { describe, expect, it } from "vitest";
import { shortfallBand } from "./capacityRunwayBands";

describe("shortfallBand", () => {
  it("stacks a zero gap on top of the available line when there is no shortfall", () => {
    const { floor, gap } = shortfallBand([{ hour: 0, totalAvailableMw: 50, essentialDemandMw: 30 }]);
    expect(floor).toEqual([50]);
    expect(gap).toEqual([0]);
  });

  it("stacks exactly essential - available on top of the available line during a shortfall", () => {
    const { floor, gap } = shortfallBand([{ hour: 13, totalAvailableMw: 20, essentialDemandMw: 62 }]);
    expect(floor).toEqual([20]);
    expect(gap).toEqual([42]);
    expect(floor[0] + gap[0]).toBe(62); // stacked total reaches the essential-demand line, not above it
  });

  it("never produces a negative gap", () => {
    const { gap } = shortfallBand([{ hour: 0, totalAvailableMw: 100, essentialDemandMw: 1 }]);
    expect(gap[0]).toBe(0);
  });
});
