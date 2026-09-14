import { describe, expect, it } from "vitest";
import { buildAlertSegment, segmentNeedsValue } from "./alertSegment";

describe("buildAlertSegment", () => {
  it("prefixes cell/group/tier with kind:value", () => {
    expect(buildAlertSegment("cell", "kesklinna-c11")).toBe("cell:kesklinna-c11");
    expect(buildAlertSegment("group", "1.1")).toBe("group:1.1");
    expect(buildAlertSegment("tier", "T0D")).toBe("tier:T0D");
  });

  it("uses the bare kind for ev_owners/vulnerable, ignoring value", () => {
    expect(buildAlertSegment("ev_owners", "anything")).toBe("ev_owners");
    expect(buildAlertSegment("vulnerable", "")).toBe("vulnerable");
  });
});

describe("segmentNeedsValue", () => {
  it("is true for cell/group/tier and false for the population-wide segments", () => {
    expect(segmentNeedsValue("cell")).toBe(true);
    expect(segmentNeedsValue("ev_owners")).toBe(false);
    expect(segmentNeedsValue("vulnerable")).toBe(false);
  });
});
