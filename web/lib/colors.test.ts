import { describe, expect, it } from "vitest";
import { hexToRgb, hexToRgba, cellFillForState, v2gAvailabilityAlpha, TIER_COLOR, TIER_ORDER } from "./colors";

describe("hexToRgb", () => {
  it("parses a hex colour into an RGB triple", () => {
    expect(hexToRgb("#8ad6ea")).toEqual([138, 214, 234]);
  });
});

describe("hexToRgba", () => {
  it("scales alpha into the 0-255 range", () => {
    expect(hexToRgba("#8ad6ea", 1)).toEqual([138, 214, 234, 255]);
    expect(hexToRgba("#8ad6ea", 0)).toEqual([138, 214, 234, 0]);
  });
});

describe("cellFillForState", () => {
  it("maps islanded to the island fill token", () => {
    expect(cellFillForState("islanded").hex).toBe("#1d7d6b");
  });

  it("maps islanded_partial to the same island hue and stroke, dimmer alpha — never plain dark", () => {
    const full = cellFillForState("islanded");
    const partial = cellFillForState("islanded_partial");
    expect(partial.hex).toBe(full.hex);
    expect(partial.stroke).toBe(full.stroke);
    expect(partial.alpha).toBeLessThan(full.alpha);
  });

  it("maps forced_off to the rotation fill token", () => {
    expect(cellFillForState("forced_off").hex).toBe("#8a8a2a");
  });

  it("maps dark to the dark fill token", () => {
    expect(cellFillForState("dark").hex).toBe("#0d1117");
  });
});

describe("v2gAvailabilityAlpha", () => {
  it("clamps the ramp to the documented 0.08-0.50 range", () => {
    expect(v2gAvailabilityAlpha(0)).toBeCloseTo(0.08, 5);
    expect(v2gAvailabilityAlpha(1)).toBeCloseTo(0.5, 5);
    expect(v2gAvailabilityAlpha(-1)).toBeCloseTo(0.08, 5);
    expect(v2gAvailabilityAlpha(2)).toBeCloseTo(0.5, 5);
  });
});

describe("TIER_COLOR / TIER_ORDER", () => {
  it("has a fixed order matching docs/design/README.md and a colour for every tier", () => {
    expect(TIER_ORDER).toEqual(["T0D", "T0", "T1", "T2", "T3", "T4"]);
    for (const tier of TIER_ORDER) {
      expect(TIER_COLOR[tier]).toMatch(/^#[0-9a-f]{6}$/);
    }
  });
});
