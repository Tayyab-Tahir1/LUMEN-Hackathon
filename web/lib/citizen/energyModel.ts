/**
 * Everyday-home energy figures, in one shape regardless of source (docs/briefs/S7-lumen-web.md
 * addendum: "one profile object" the home/crisis/welfare screens read from). Two sources feed it:
 * - The three demo personas (`ev_owner_lasnamae`, `prosumer_pirita`, `family_kesklinn`): server
 *   truth from `GET /consumers/{persona}` (`sim/lumen_sim/api/personas.py`), mapped as-is.
 * - Any other onboarded profile: no server persona exists for an arbitrary real household, so this
 *   module mirrors `personas.py`'s illustrative shapes client-side (same load/price curve
 *   constants, same "illustrative, not measured" honesty) parameterised by the profile's own
 *   household size, heating and vehicle -- not fabricated per-household telemetry, an estimate
 *   built the same documented way the sim already builds one for its three personas.
 */

import type { components } from "@/lib/api/types";
import type { EvModel } from "./evModels";
import type { CitizenProfile } from "./profile";
import { resolveEverydayExtras } from "@/lib/api/queriesS8/everyday";
import type { EverydayExtras } from "@/lib/api/fixtures/s8/everyday";

type ConsumerPersonaResponse = components["schemas"]["ConsumerPersonaResponse"];

// `ev_session` is a raw `dict | None` on the wire (schemas.py's documented simplification), so
// openapi-typescript can only generate `{[key: string]: unknown} | null` for it -- there is no
// narrower generated type to cast to. Read each field defensively instead of trusting an `as`
// (S7 fix round item 20): a shape drift on the backend produces a dropped EV session, not a wrong
// number silently rendered as if it were real.
function readEvSession(ev: Record<string, unknown>): EvSessionView | null {
  const kwh = ev.kwh;
  const costEur = ev.cost_eur;
  const smartChargingSavingsEur = ev.smart_charging_savings_eur;
  const socPct = ev.soc_pct;
  const nextDeparture = ev.next_departure;
  if (
    typeof kwh !== "number" ||
    typeof costEur !== "number" ||
    typeof smartChargingSavingsEur !== "number" ||
    typeof socPct !== "number" ||
    typeof nextDeparture !== "string"
  ) {
    return null;
  }
  return { kwh, costEur, smartChargingSavingsEur, socPct, nextDeparture, v2gCapable: true };
}

/** Maps the server-authoritative persona payload (the 3 demo personas) into the same shape a
 * client-computed profile estimate produces, so the everyday/crisis screens have one input type
 * regardless of source. */
export function energyModelFromPersonaResponse(resp: ConsumerPersonaResponse): EverydayEnergyModel {
  const ev = resp.ev_session;
  return {
    outageGroup: resp.outage_group,
    shareRing: resp.share_ring,
    consumptionKwhByHour: resp.consumption_kwh_by_hour,
    priceEurPerMwhByHour: resp.price_eur_per_mwh_by_hour,
    offPeakCostEur: resp.off_peak_cost_eur,
    peakCostEur: resp.peak_cost_eur,
    evSession: ev ? readEvSession(ev) : null,
    pvProductionKwhByHour: resp.pv_production_kwh_by_hour ?? null,
    exportEarningsEur: resp.export_earnings_eur,
    co2AvoidedKgToday: resp.co2_avoided_kg,
    // `resp` is the real, live `GET /consumers/{persona}` response, which now carries these three
    // fields for real (docs/API.md "S8 additions · Everyday-mode data") -- `resolveEverydayExtras`
    // reads them straight off it and only falls back to its fixture if a field is somehow missing.
    extras: resolveEverydayExtras(resp.pv_production_kwh_by_hour != null, resp),
  };
}

export interface EvSessionView {
  kwh: number;
  costEur: number;
  smartChargingSavingsEur: number;
  socPct: number;
  nextDeparture: string;
  v2gCapable: boolean;
}

export interface EverydayEnergyModel {
  outageGroup: string;
  shareRing: string[];
  consumptionKwhByHour: number[];
  priceEurPerMwhByHour: number[];
  offPeakCostEur: number;
  peakCostEur: number;
  evSession: EvSessionView | null;
  pvProductionKwhByHour: number[] | null;
  exportEarningsEur: number;
  co2AvoidedKgToday: number;
  /** S8 everyday-mode fields (carbon curve, PV forecast band, week-on-week) — real when this model
   * came from a live persona response, illustrative-fixture otherwise (`buildEnergyModelForProfile`,
   * no server persona exists for an arbitrary onboarded household). */
  extras: EverydayExtras;
}

// Mirrors sim/lumen_sim/api/personas.py's _LOAD_SHAPE/_PRICE_SHAPE exactly -- kept in sync by hand
// since this module's whole point is to reproduce that file's documented illustrative shapes for
// households the server has no persona for.
const LOAD_SHAPE = [
  0.02, 0.02, 0.02, 0.02, 0.02, 0.03, 0.05, 0.06, 0.05, 0.04, 0.04, 0.04, 0.04, 0.04, 0.04, 0.04,
  0.05, 0.07, 0.08, 0.07, 0.05, 0.04, 0.03, 0.02,
];
const PRICE_SHAPE = [
  0.75, 0.7, 0.68, 0.68, 0.72, 0.85, 1.05, 1.15, 1.05, 0.95, 0.9, 0.9, 0.9, 0.9, 0.95, 1.0, 1.1,
  1.25, 1.3, 1.15, 1.0, 0.9, 0.82, 0.78,
];
export const PEAK_HOURS = new Set<number>(Array.from({ length: 16 }, (_, i) => i + 7)); // 07:00-22:59
const EXPORT_TARIFF_EUR_PER_KWH = 0.08;
// S7 fix round item 6: named so it's the same number in the crisis "€ earned" display
// (CrisisEnergyCard.tsx) and the V2G consent step's compensation summary (StepV2G.tsx) -- these
// were previously two independent hardcoded `0.4`s that could silently drift apart.
export const CRISIS_TARIFF_EUR_PER_KWH = 0.4;
export const GRID_CARBON_INTENSITY_KG_PER_KWH = 0.5; // sim/lumen_sim/kpi/metrics.py's constant
const DEFAULT_SPOT_PRICE_EUR_PER_MWH = 80.0;
const BASE_KWH_PER_PERSON_PER_DAY = 4.0; // matches family_kesklinn's 12 kWh / 3 people in personas.py
const ELECTRIC_HEATING_MULTIPLIER = 1.5; // heat_pump/electric heating draws materially more than district/gas

function costEur(kwhByHour: number[], priceByHour: number[], predicate: (hour: number) => boolean): number {
  let total = 0;
  for (let hour = 0; hour < 24; hour++) {
    if (predicate(hour)) total += (kwhByHour[hour] * priceByHour[hour]) / 1000;
  }
  return Math.round(total * 10000) / 10000;
}

/** Illustrative daylight PV curve (no live irradiance passed): a bell centred on midday, scaled to
 * `pvKwp`. Used only as a fallback -- callers with an Open-Meteo snapshot should derive production
 * from real `shortwave_radiation` instead (same approach `personas.py` takes when it has one). */
function syntheticPvCurve(pvKwp: number): number[] {
  return Array.from({ length: 24 }, (_, hour) => {
    const daylightFactor = Math.max(0, Math.sin(((hour - 6) / 12) * Math.PI));
    return pvKwp * daylightFactor * 0.6;
  });
}

export function estimateDailyKwh(profile: CitizenProfile): number {
  const base = profile.householdSize * BASE_KWH_PER_PERSON_PER_DAY;
  const heatingMultiplier = profile.heating === "heat_pump" || profile.heating === "electric" ? ELECTRIC_HEATING_MULTIPLIER : 1;
  return base * heatingMultiplier;
}

export function buildEnergyModelForProfile(
  profile: CitizenProfile,
  spotPriceEurPerMwh: number | null,
  evModel: EvModel | null,
  irradianceByHour: number[] | null,
): EverydayEnergyModel {
  const spotPrice = spotPriceEurPerMwh ?? DEFAULT_SPOT_PRICE_EUR_PER_MWH;
  const dailyKwh = estimateDailyKwh(profile);
  const consumptionKwhByHour = LOAD_SHAPE.map((frac) => dailyKwh * frac);
  const priceEurPerMwhByHour = PRICE_SHAPE.map((mult) => spotPrice * mult);

  const offPeakCostEur = costEur(consumptionKwhByHour, priceEurPerMwhByHour, (h) => !PEAK_HOURS.has(h));
  const peakCostEur = costEur(consumptionKwhByHour, priceEurPerMwhByHour, (h) => PEAK_HOURS.has(h));

  let evSession: EvSessionView | null = null;
  if (profile.vehicle && evModel) {
    const kwh = Math.min(22, evModel.batteryKwh * 0.4);
    const overnightPrice = spotPrice * PRICE_SHAPE[2];
    const cheapestMultiplier = Math.min(...PRICE_SHAPE);
    evSession = {
      kwh,
      costEur: Math.round(((kwh * overnightPrice) / 1000) * 100) / 100,
      smartChargingSavingsEur: Math.round(((kwh * spotPrice * (1 - cheapestMultiplier)) / 1000) * 100) / 100,
      socPct: Math.min(95, profile.vehicle.minSocAtDeparturePct + 15),
      nextDeparture: profile.vehicle.usualDepartureTime,
      v2gCapable: evModel.v2gCapable,
    };
  }

  let pvProductionKwhByHour: number[] | null = null;
  let exportEarningsEur = 0;
  let co2AvoidedKgToday = 0;
  if (profile.hasPV && profile.pvKwp) {
    pvProductionKwhByHour = irradianceByHour
      ? irradianceByHour.slice(0, 24).map((irradiance) => (profile.pvKwp! * Math.max(0, irradiance)) / 1000)
      : syntheticPvCurve(profile.pvKwp);
    const producedTotal = pvProductionKwhByHour.reduce((a, b) => a + b, 0);
    const exportedKwh = Math.max(0, producedTotal - dailyKwh * 0.4);
    exportEarningsEur = Math.round(exportedKwh * EXPORT_TARIFF_EUR_PER_KWH * 100) / 100;
    co2AvoidedKgToday = Math.round(exportedKwh * GRID_CARBON_INTENSITY_KG_PER_KWH * 100) / 100;
  }

  return {
    outageGroup: profile.outageGroup,
    shareRing: [],
    consumptionKwhByHour,
    priceEurPerMwhByHour,
    offPeakCostEur,
    peakCostEur,
    evSession,
    pvProductionKwhByHour,
    exportEarningsEur,
    co2AvoidedKgToday,
    extras: resolveEverydayExtras(pvProductionKwhByHour != null),
  };
}

export function projectedMonthlyBillEur(model: EverydayEnergyModel): number {
  const todayCostEur = model.offPeakCostEur + model.peakCostEur;
  return Math.round(todayCostEur * 30.4 * 100) / 100;
}

export function shiftableOffPeakSavingsEur(model: EverydayEnergyModel, shiftKwh: number): number {
  const peakPrices = model.priceEurPerMwhByHour.filter((_, hour) => PEAK_HOURS.has(hour));
  const offPeakPrices = model.priceEurPerMwhByHour.filter((_, hour) => !PEAK_HOURS.has(hour));
  // A profile-estimate model always has a full 24h shape, but a server-driven one is only as good
  // as what `GET /consumers/{persona}` returned -- guard the empty-array case (item 16) so a short
  // or missing hour series shows "€0" instead of NaN.
  if (peakPrices.length === 0 || offPeakPrices.length === 0) return 0;
  const avgPeak = peakPrices.reduce((a, b) => a + b, 0) / peakPrices.length;
  const avgOffPeak = offPeakPrices.reduce((a, b) => a + b, 0) / offPeakPrices.length;
  const dailySavings = (shiftKwh * (avgPeak - avgOffPeak)) / 1000;
  return Math.round(dailySavings * 30.4 * 100) / 100;
}
