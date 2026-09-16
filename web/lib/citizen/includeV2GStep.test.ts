import { describe, expect, it } from "vitest";
import { includeV2GStepFor } from "./includeV2GStep";

describe("includeV2GStepFor", () => {
  it("is false with no vehicle", () => {
    expect(includeV2GStepFor({})).toBe(false);
  });

  it("is false for a vehicle model that isn't V2G-capable", () => {
    expect(includeV2GStepFor({ vehicle: { modelId: "not-a-real-model", year: 2023, homeCharger: "none", usualDepartureTime: "07:00", minSocAtDeparturePct: 30 } })).toBe(false);
  });

  it("is true for a known V2G-capable model", () => {
    expect(includeV2GStepFor({ vehicle: { modelId: "hyundai-ioniq-5", year: 2023, homeCharger: "ac11", usualDepartureTime: "07:00", minSocAtDeparturePct: 30 } })).toBe(true);
  });
});
