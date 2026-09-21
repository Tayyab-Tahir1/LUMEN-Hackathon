import { describe, expect, it } from "vitest";
import {
  buildEnergyModelForProfile,
  energyModelFromPersonaResponse,
  estimateDailyKwh,
  projectedMonthlyBillEur,
} from "./energyModel";
import { createEmptyDraft, type CitizenProfile } from "./profile";
import { EV_MODELS } from "./evModels";

function fullProfile(overrides: Partial<CitizenProfile> = {}): CitizenProfile {
  return {
    ...(createEmptyDraft() as CitizenProfile),
    name: "Test",
    address: "Test 1",
    cellId: "c1",
    districtId: "d1",
    outageGroup: "g1",
    ...overrides,
  };
}

describe("estimateDailyKwh", () => {
  it("scales with household size", () => {
    expect(estimateDailyKwh(fullProfile({ householdSize: 3, heating: "district" }))).toBeCloseTo(12);
  });

  it("applies the electric-heating multiplier", () => {
    expect(estimateDailyKwh(fullProfile({ householdSize: 3, heating: "heat_pump" }))).toBeCloseTo(18);
  });
});

describe("buildEnergyModelForProfile", () => {
  it("splits peak/off-peak cost and never returns NaN", () => {
    const model = buildEnergyModelForProfile(fullProfile({ householdSize: 2, heating: "district" }), 80, null, null);
    expect(model.offPeakCostEur).toBeGreaterThan(0);
    expect(model.peakCostEur).toBeGreaterThan(0);
    expect(Number.isNaN(model.offPeakCostEur)).toBe(false);
  });

  it("includes an EV session only when both a vehicle and an EV model are given", () => {
    const withVehicle = fullProfile({
      vehicle: { modelId: "hyundai-ioniq-5", year: 2024, homeCharger: "ac11", usualDepartureTime: "07:30", minSocAtDeparturePct: 50 },
    });
    const evModel = EV_MODELS.find((m) => m.id === "hyundai-ioniq-5")!;
    const model = buildEnergyModelForProfile(withVehicle, 80, evModel, null);
    expect(model.evSession).not.toBeNull();
    expect(model.evSession!.kwh).toBeGreaterThan(0);

    const withoutVehicle = buildEnergyModelForProfile(fullProfile(), 80, null, null);
    expect(withoutVehicle.evSession).toBeNull();
  });

  it("computes PV export/CO2 only when hasPV is set", () => {
    const withPv = buildEnergyModelForProfile(fullProfile({ hasPV: true, pvKwp: 6 }), 80, null, null);
    expect(withPv.pvProductionKwhByHour).not.toBeNull();
    const withoutPv = buildEnergyModelForProfile(fullProfile(), 80, null, null);
    expect(withoutPv.pvProductionKwhByHour).toBeNull();
    expect(withoutPv.exportEarningsEur).toBe(0);
  });
});

describe("projectedMonthlyBillEur", () => {
  it("scales today's cost by ~30.4 days", () => {
    const model = buildEnergyModelForProfile(fullProfile({ householdSize: 3 }), 80, null, null);
    const bill = projectedMonthlyBillEur(model);
    expect(bill).toBeCloseTo((model.offPeakCostEur + model.peakCostEur) * 30.4, 1);
  });
});

describe("energyModelFromPersonaResponse", () => {
  it("maps the server persona shape through unchanged", () => {
    const model = energyModelFromPersonaResponse({
      persona: "family_kesklinn",
      cell_id: "c1",
      district_id: "d1",
      outage_group: "g4",
      share_ring: ["c2", "c3"],
      consumption_kwh_by_hour: Array(24).fill(0.5),
      price_eur_per_mwh_by_hour: Array(24).fill(80),
      off_peak_cost_eur: 1.2,
      peak_cost_eur: 0.8,
      ev_session: null,
      pv_production_kwh_by_hour: null,
      export_earnings_eur: 0,
      co2_avoided_kg: 0,
      carbon_g_per_kwh_by_hour: Array(24).fill(120),
      pv_forecast_kw: null,
      week_on_week: { this_week_kwh: 12, last_week_kwh: 11, delta_pct: 9.1 },
    });
    expect(model.outageGroup).toBe("g4");
    expect(model.shareRing).toEqual(["c2", "c3"]);
    expect(model.evSession).toBeNull();
  });
});
