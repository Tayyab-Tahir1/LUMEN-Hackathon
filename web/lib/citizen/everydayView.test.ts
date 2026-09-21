import { describe, expect, it } from "vitest";
import { co2FromCarbonCurve, projectedMonthlyBill, pvForecastBand, shiftTipKwh } from "./everydayView";

describe("shiftTipKwh", () => {
  it("returns 0 for an empty usage series", () => {
    expect(shiftTipKwh([])).toBe(0);
  });

  it("is 20% of peak-hour consumption, clamped to [1, 10] kWh", () => {
    const usage = Array.from({ length: 24 }, (_, h) => (h >= 7 && h < 23 ? 2 : 0.5)); // 16 peak hours x 2 kWh = 32
    expect(shiftTipKwh(usage)).toBeCloseTo(6.4, 5);
  });

  it("clamps to the floor when peak usage is tiny", () => {
    const usage = Array.from({ length: 24 }, () => 0.05);
    expect(shiftTipKwh(usage)).toBe(1);
  });

  it("clamps to the ceiling when peak usage is very high", () => {
    const usage = Array.from({ length: 24 }, () => 10);
    expect(shiftTipKwh(usage)).toBe(10);
  });
});

describe("projectedMonthlyBill", () => {
  it("scales the real week-on-week total by 30.4/7 days at the given average tariff", () => {
    const bill = projectedMonthlyBill({ this_week_kwh: 84, last_week_kwh: 91, delta_pct: -7.7 }, 80);
    // 84 kWh * 80 EUR/MWh / 1000 = 6.72 EUR this week; x 30.4/7
    expect(bill).toBeCloseTo(6.72 * (30.4 / 7), 2);
  });

  it("returns 0 for a zero-usage week", () => {
    expect(projectedMonthlyBill({ this_week_kwh: 0, last_week_kwh: 0, delta_pct: 0 }, 80)).toBe(0);
  });
});

describe("co2FromCarbonCurve", () => {
  it("sums usage x carbon intensity per hour, in kg", () => {
    const usage = [1, 2, 3];
    const carbon = [500, 500, 500]; // g/kWh
    // (1+2+3) kWh * 500 g/kWh = 3000 g = 3 kg
    expect(co2FromCarbonCurve(usage, carbon)).toBe(3);
  });

  it("falls back to the curve's first hour when it's shorter than the usage series", () => {
    expect(co2FromCarbonCurve([1, 1], [500])).toBe(1);
  });

  it("returns 0 for empty usage", () => {
    expect(co2FromCarbonCurve([], [500])).toBe(0);
  });
});

describe("pvForecastBand", () => {
  it("returns an empty series for a persona/profile with no PV", () => {
    expect(pvForecastBand(null)).toEqual([]);
  });

  it("pairs each forecast value with its hour", () => {
    expect(pvForecastBand([0, 1, 2])).toEqual([
      { hour: 0, pvKw: 0 },
      { hour: 1, pvKw: 1 },
      { hour: 2, pvKw: 2 },
    ]);
  });
});
