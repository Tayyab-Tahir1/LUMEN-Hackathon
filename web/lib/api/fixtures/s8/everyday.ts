/**
 * Fixtures for the three fields `GET /consumers/{persona}` and
 * `GET /citizen/profiles/{id}/everyday` gain (docs/API.md "Everyday-mode data"), now live and
 * present on the generated `ConsumerPersonaResponse`. Types are a `Pick` of that generated schema
 * rather than a duplicate, so there is nothing left to drift.
 */
import type { components } from "@/lib/api/types";

export type WeekOnWeek = components["schemas"]["WeekOnWeek"];
export type EverydayExtras = Pick<components["schemas"]["ConsumerPersonaResponse"], "carbon_g_per_kwh_by_hour" | "pv_forecast_kw" | "week_on_week">;

// Illustrative day/night shape around the sim's GRID_CARBON_INTENSITY_KG_PER_KWH (0.5 kg/kWh =
// 500 g/kWh, `lib/citizen/energyModel.ts`): a bit cleaner overnight (more baseload/wind), a bit
// dirtier at the evening peak (gas/import-heavy) — same "documented synthetic shape" convention as
// personas.py's own LOAD_SHAPE/PRICE_SHAPE, not a real production-mix feed.
const CARBON_SHAPE = [
  0.86, 0.84, 0.82, 0.82, 0.84, 0.9, 1.0, 1.08, 1.04, 0.98, 0.94, 0.92, 0.92, 0.94, 0.98, 1.02, 1.08,
  1.18, 1.22, 1.14, 1.04, 0.96, 0.9, 0.88,
];
const GRID_CARBON_G_PER_KWH = 500;

function carbonCurve(): number[] {
  return CARBON_SHAPE.map((m) => Math.round(GRID_CARBON_G_PER_KWH * m));
}

// Bell curve centred on midday for a 6 kWp system (PV_SYSTEM_KWP in personas.py's prosumer_pirita).
function pvForecastCurve(pvKwp = 6.0): number[] {
  return Array.from({ length: 24 }, (_, hour) => {
    const daylight = Math.max(0, Math.sin(((hour - 6) / 12) * Math.PI));
    return Math.round(pvKwp * daylight * 0.7 * 100) / 100;
  });
}

export const EVERYDAY_EXTRAS_FIXTURE_NO_PV: EverydayExtras = {
  carbon_g_per_kwh_by_hour: carbonCurve(),
  pv_forecast_kw: null,
  week_on_week: { this_week_kwh: 84.0, last_week_kwh: 91.0, delta_pct: -7.7 },
};

export const EVERYDAY_EXTRAS_FIXTURE_PV: EverydayExtras = {
  carbon_g_per_kwh_by_hour: carbonCurve(),
  pv_forecast_kw: pvForecastCurve(),
  week_on_week: { this_week_kwh: 112.0, last_week_kwh: 98.0, delta_pct: 14.3 },
};
