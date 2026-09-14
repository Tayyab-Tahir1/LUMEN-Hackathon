import { describe, expect, it } from "vitest";
import { smallTierMarkerSpec } from "./siteMarkerSpec";

describe("smallTierMarkerSpec", () => {
  it("maps pharmacy/fuel to T1 colour", () => {
    expect(smallTierMarkerSpec({ kind: "pharmacy", tier: "T1" })).toEqual({ kind: "pharmacy", shape: "circle", bg: "#d95926", ink: "#ffffff" });
    expect(smallTierMarkerSpec({ kind: "fuel", tier: "T1" })?.kind).toBe("fuel");
  });

  it("maps supermarket to T2 colour and charger/industrial to T4", () => {
    expect(smallTierMarkerSpec({ kind: "supermarket", tier: "T2" })?.bg).toBe("#199e70");
    expect(smallTierMarkerSpec({ kind: "charger", tier: "T4" })?.bg).toBe("#c98500");
    expect(smallTierMarkerSpec({ kind: "industrial", tier: "T4" })?.bg).toBe("#c98500");
  });

  it("returns null for kinds outside the small-tier set", () => {
    expect(smallTierMarkerSpec({ kind: "hospital", tier: "T0" })).toBeNull();
    expect(smallTierMarkerSpec({ kind: "school", tier: "T1" })).toBeNull();
  });
});
