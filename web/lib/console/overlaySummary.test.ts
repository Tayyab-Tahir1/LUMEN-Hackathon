import { describe, expect, it } from "vitest";
import { overlaySummaryLabel } from "./overlaySummary";

describe("overlaySummaryLabel", () => {
  it("returns null when there is no overlay row at all", () => {
    expect(overlaySummaryLabel(null)).toBeNull();
    expect(overlaySummaryLabel(undefined)).toBeNull();
  });

  it("returns null when every known count is zero (an overlay row that imported nothing)", () => {
    expect(overlaySummaryLabel({ critical_sites: 0, gensets: 0, chargers: 0, outage_groups: 0 })).toBeNull();
  });

  it("lists only the non-zero known counts, in a fixed order", () => {
    expect(overlaySummaryLabel({ critical_sites: 12, gensets: 3, chargers: 0, outage_groups: 0 })).toBe(
      "City data applied: 12 sites, 3 gensets",
    );
  });

  it("ignores an unrecognized key rather than printing a raw/unlabelled count", () => {
    expect(overlaySummaryLabel({ critical_sites: 1, some_future_kind: 99 })).toBe("City data applied: 1 sites");
  });
});
