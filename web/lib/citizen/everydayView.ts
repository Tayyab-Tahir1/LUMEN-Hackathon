/**
 * Everyday-mode view-model functions for the S8 polish pass (docs/briefs/S8-lumen-web.md item 6):
 * a real "shift X kWh" tip, a monthly bill projected from the new `week_on_week` field, CO2 from the
 * real hourly carbon-intensity curve instead of the flat `GRID_CARBON_INTENSITY_KG_PER_KWH`
 * constant, and the PV forecast band series. Pure and unit-tested (everydayView.test.ts) — no
 * network or React here, only arithmetic over already-fetched arrays.
 */

import { PEAK_HOURS } from "./energyModel";

export interface WeekOnWeek {
  this_week_kwh: number;
  last_week_kwh: number;
  delta_pct: number;
}

const SHIFT_FRACTION_OF_PEAK = 0.2;
const SHIFT_MIN_KWH = 1;
const SHIFT_MAX_KWH = 10;

/** Suggested off-peak shift: 20% of today's peak-hour consumption, clamped to a plausible
 * single-household range. Replaces the hardcoded `SHIFT_TIP_KWH = 3` in EverydayHome.tsx (S7/S8
 * carry-over note: "shift X kWh tip computed from real peak/off-peak split", not a fixed number). */
export function shiftTipKwh(usageKwhByHour: number[]): number {
  if (usageKwhByHour.length === 0) return 0;
  const peakKwh = usageKwhByHour.reduce((sum, kwh, hour) => (PEAK_HOURS.has(hour) ? sum + kwh : sum), 0);
  const raw = peakKwh * SHIFT_FRACTION_OF_PEAK;
  return Math.min(SHIFT_MAX_KWH, Math.max(SHIFT_MIN_KWH, Math.round(raw * 10) / 10));
}

const DAYS_PER_MONTH = 30.4;
const DAYS_PER_WEEK = 7;

/** Projected monthly bill from the real week-on-week total (better grounded than one day's usage
 * extrapolated x30.4) at the profile's own average hourly tariff. */
export function projectedMonthlyBill(weekOnWeek: WeekOnWeek, avgPriceEurPerMwh: number): number {
  const weeklyCostEur = (weekOnWeek.this_week_kwh * avgPriceEurPerMwh) / 1000;
  return Math.round(weeklyCostEur * (DAYS_PER_MONTH / DAYS_PER_WEEK) * 100) / 100;
}

/** CO2 from the real hourly grid-carbon-intensity curve, replacing the flat
 * `GRID_CARBON_INTENSITY_KG_PER_KWH` constant ImpactTiles.tsx used to multiply by. Falls back to the
 * curve's first value for any hour past the end of a short/mismatched series rather than treating
 * it as zero-carbon. */
export function co2FromCarbonCurve(usageKwhByHour: number[], carbonGPerKwhByHour: number[]): number {
  if (usageKwhByHour.length === 0 || carbonGPerKwhByHour.length === 0) return 0;
  let totalG = 0;
  for (let hour = 0; hour < usageKwhByHour.length; hour++) {
    totalG += usageKwhByHour[hour] * (carbonGPerKwhByHour[hour] ?? carbonGPerKwhByHour[0]);
  }
  return Math.round((totalG / 1000) * 100) / 100;
}

export interface PvForecastBandPoint {
  hour: number;
  pvKw: number;
}

/** PV production + forecast band series for `PvForecastCard.tsx`; empty for a non-PV persona. */
export function pvForecastBand(pvForecastKw: number[] | null): PvForecastBandPoint[] {
  if (!pvForecastKw) return [];
  return pvForecastKw.map((pvKw, hour) => ({ hour, pvKw }));
}
