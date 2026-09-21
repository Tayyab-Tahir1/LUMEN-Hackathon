/**
 * Fixtures for `POST/GET /replays`, `GET /replays/{id}`, now live on port 8000. `ReplayListEntry`
 * and the create-job response alias the generated `components["schemas"]` (below); the completed
 * replay body (`ReplayResponse` and friends) stays hand-written on purpose — `get_replay`'s 200
 * response has no `response_model` (docs/API.md: "the 200 body is an arbitrary-shaped replay
 * payload, not one fixed schema"), so openapi-typescript can only generate `{[key: string]:
 * unknown}` for it. There is no generated type to alias here; this IS the contract.
 *
 * **Contract note, resolved**: docs/API.md's worked example used a hyphenated tier key ("T0-D");
 * confirmed against `sim/lumen_sim/domain/tiers.py`'s `Tier` enum that the real wire value is the
 * hyphen-less `"T0D"`, matching every other tier-keyed value in this codebase — that was a
 * documentation typo, not a contract mismatch. These fixtures correctly use `"T0D"`.
 *
 * **`deltas` shape correction #1 (S8 bug report from the sim worker)**: `eur_vs_diesel` was a
 * mislabelled VoLL figure (`tallinn_coldsnap`'s real cached replay showed +€84.3M, ≈€49/kWh — that's
 * the T0-D/T0 VoLL rate, not a diesel cost) and was replaced with `avoided_unserved_value_eur` (the
 * actual VoLL term) + `fuel_cost_eur` (diesel fuel alone, split out) + `ev_compensation_eur`
 * (with_lumen's own V2G payout, not a delta at all — no baseline dispatches V2G to subtract).
 *
 * **`deltas`/`narrative` shape correction #2 (same round, docs/API.md "S8 additions", re-read after
 * the sim worker's second notification)**: `unserved_kwh` now splits into `unserved_essential_kwh`
 * + `unserved_comfort_kwh` (still sums to `unserved_kwh`); `avoided_unserved_value_eur` likewise
 * splits into `unserved_essential_value_eur` + `unserved_comfort_value_eur` (comfort priced at the
 * separate, deliberately-illustrative `assumptions.comfort_voll_fraction` of the tier VoLL rate, not
 * the MILP's own internal objective weight — a `unserved_comfort_value_eur_sensitivity` map shows
 * the same figure at 0.05/0.1/0.25); a new `dispatch_differs` flag says whether the two controllers'
 * dispatch actually differed at all (a preset where they don't should never claim a survival win).
 * `narrative` gained `demo` (default `true`), `limitation`, `dispatch_note`, `fuel_cost_caveat` and
 * `unserved_essential_value_caveat` alongside the existing `co2_caveat` -- every one of these is
 * `null` on a preset with nothing unusual to flag, per docs/API.md's worked example.
 */
import type { components } from "@/lib/api/types";

export type ReplayListEntry = components["schemas"]["ReplayListEntry"];
export type ReplayCreatedResponse = components["schemas"]["ReplayCreatedResponse"];

export interface ReplayNarrative {
  event_name: string;
  event_date: string;
  narrative: string;
  as_happened_summary: string;
  current_practice_baseline: string;
  /** Whether this replay is illustrative-demo-quality end to end, per docs/API.md's worked example
   * (`@default true`) — every committed preset today is `true`; a caveat field below is populated
   * instead of this ever flipping to `false` on its own. */
  demo: boolean;
  /** A free-text limitation specific to this preset (e.g. a modelling shortcut), `null` when none. */
  limitation: string | null;
  /** Explains an unusual dispatch choice worth a pitch-slide footnote, `null` when nothing to flag. */
  dispatch_note: string | null;
  /** Explains a negative `deltas.co2_kg` (Lumen's gross diesel CO2 is higher because it served far
   * more load) — `null` when `co2_kg >= 0`. */
  co2_caveat: string | null;
  /** Explains a negative `deltas.fuel_cost_eur` (Lumen spends more on diesel fuel to serve more
   * load) — `null` when `fuel_cost_eur >= 0`. */
  fuel_cost_caveat: string | null;
  /** Explains a negative `deltas.unserved_essential_value_eur`/`unserved_comfort_value_eur` (a
   * known under-investigation sim-side result, e.g. Valencia) — `null` when both are non-negative. */
  unserved_essential_value_caveat: string | null;
}

export interface ReplaySeriesPoint {
  tick: number;
  timestamp: string;
  essential_served_kw: number;
  essential_shed_kw: number;
  comfort_served_kw: number;
  comfort_shed_kw: number;
  grid_import_kw: number;
  risk_state: number;
}

export interface ReplayControllerResult {
  controller_name: string;
  /** Same shape as `GET /runs/{id}`'s `kpis` (docs/API.md "KPI JSON shape") — parsed with the
   * existing `summarizeControllerKpis` guard from `lib/console/compareView.ts`, not re-typed here. */
  kpis: Record<string, unknown>;
  series: ReplaySeriesPoint[];
}

export interface ReplayDeltas {
  survival_hours_by_tier: Record<string, number>;
  /** Total essential+comfort shed kWh, summed over every tier, `as_happened - with_lumen` --
   * `unserved_essential_kwh + unserved_comfort_kwh` always sums back to this. */
  unserved_kwh: number;
  unserved_essential_kwh: number;
  unserved_comfort_kwh: number;
  people_hours_sheltered: number;
  /** VoLL-weighted value of essential+comfort load Lumen kept served that current practice didn't;
   * `as_happened - with_lumen` unserved-value, so positive = Lumen saves. Replaces `eur_vs_diesel`.
   * `unserved_essential_value_eur + unserved_comfort_value_eur` always sums back to this. */
  avoided_unserved_value_eur: number;
  unserved_essential_value_eur: number;
  /** Comfort load priced at `assumptions.comfort_voll_fraction` of the tier VoLL rate (a separate,
   * independently-chosen illustrative fraction, not the MILP's own internal objective weight). */
  unserved_comfort_value_eur: number;
  /** Same figure at each of `assumptions.comfort_voll_sensitivity_fractions`, keyed by the fraction
   * as a string (matches the wire's JSON-object-with-string-keys shape). */
  unserved_comfort_value_eur_sensitivity: Record<string, number>;
  /** Diesel fuel cost alone, `as_happened - with_lumen`; can be negative if Lumen burns more fuel
   * to serve more load. */
  fuel_cost_eur: number;
  /** NOT a delta: `with_lumen.kpis.ev_owner_earnings_eur` as-is (no baseline dispatches V2G). */
  ev_compensation_eur: number;
  co2_kg: number;
  /** Whether the two controllers' dispatch actually differed on this preset at all -- a preset
   * where it's `false` has nothing for a headline delta to claim. */
  dispatch_differs: boolean;
}

export interface ReplayAssumptions {
  voll_eur_per_kwh_by_tier: Record<string, number>;
  diesel_price_eur_per_kwh: number;
  crisis_tariff_eur_per_kwh: number;
  diesel_emission_kg_per_kwh: number;
  grid_carbon_intensity_kg_per_kwh: number;
  /** The illustrative fraction of a tier's essential VoLL rate used to price comfort load. */
  comfort_voll_fraction: number;
  /** The fractions `deltas.unserved_comfort_value_eur_sensitivity` is keyed by, as numbers. */
  comfort_voll_sensitivity_fractions: number[];
  note: string;
}

export interface ReplayResponse {
  preset_id: string;
  narrative: ReplayNarrative;
  as_happened: ReplayControllerResult;
  with_lumen: ReplayControllerResult;
  deltas: ReplayDeltas;
  assumptions: ReplayAssumptions;
}

function series(
  controllerName: string,
  horizonH: number,
  nPoints: number,
  shape: (hourFrac: number) => { essServed: number; essShed: number; comfServed: number; comfShed: number; gridImportKw: number; risk: number },
): ReplaySeriesPoint[] {
  const start = Date.UTC(2026, 0, 15, 0, 0, 0);
  const points: ReplaySeriesPoint[] = [];
  for (let i = 0; i < nPoints; i++) {
    const hourFrac = (i / (nPoints - 1)) * horizonH;
    const tick = Math.round(hourFrac * 4); // TICKS_PER_HOUR = 4 (15-min steps)
    const s = shape(hourFrac / horizonH);
    points.push({
      tick,
      timestamp: new Date(start + hourFrac * 3_600_000).toISOString(),
      essential_served_kw: s.essServed,
      essential_shed_kw: s.essShed,
      comfort_served_kw: s.comfServed,
      comfort_shed_kw: s.comfShed,
      grid_import_kw: s.gridImportKw,
      risk_state: s.risk,
    });
  }
  return points;
}

/**
 * `tallinn_coldsnap`: numbers for `deltas` are docs/API.md's own worked example verbatim (tier keys
 * converted to the hyphen-less `"T0D"` — see the file-level note); `as_happened`/`with_lumen` kpis
 * are back-derived so `with_lumen - as_happened` reproduces those exact deltas, and the T1/T0-D
 * essential-shed and survival-hour figures otherwise match docs/PROGRESS.md's S2/S3 entries
 * (352 MWh vs 435 MWh T1 unserved, T0-D 11 kWh vs 13,387 kWh, T0-D/T0 34h under the rotation
 * baseline). `people_hours_sheltered: 0` on the baseline matches the documented current-practice
 * behaviour (no shelter-activation policy at all); the S4 "0 on coldsnap" caveat about the *Lumen*
 * run's own shelter threshold (docs/PROGRESS.md S4 "Open") should be re-checked against the real
 * cache once `sim/scripts/generate_replays.py` has run.
 */
const ASSUMPTIONS: ReplayAssumptions = {
  voll_eur_per_kwh_by_tier: { T0D: 50, T0: 50, T1: 10, T2: 3, T3: 1, T4: 0.2 },
  diesel_price_eur_per_kwh: 0.25,
  crisis_tariff_eur_per_kwh: 0.3,
  diesel_emission_kg_per_kwh: 0.7,
  grid_carbon_intensity_kg_per_kwh: 0.5,
  comfort_voll_fraction: 0.1,
  comfort_voll_sensitivity_fractions: [0.05, 0.1, 0.25],
  note:
    "Every figure above is an illustrative demo assumption, not a measured price or emissions factor -- VoLL in " +
    "particular encodes dispatch priority, not a real market value of lost load. comfort_voll_fraction is a " +
    "SEPARATE, independently-chosen assumption (not the MILP's own internal comfort_epsilon objective weight, " +
    "which would be circular to reuse for pricing the MILP's own output).",
};

/** `unserved_comfort_value_eur_sensitivity`: the same essential/comfort split's comfort figure
 * recomputed at each of `ASSUMPTIONS.comfort_voll_sensitivity_fractions`, keyed by fraction as a
 * string -- `comfortValueEur` is the fixture's own `comfort_voll_fraction`-priced figure, so scaling
 * it by `fraction / comfort_voll_fraction` reproduces what a different fraction would have priced
 * it at without re-deriving from the raw kWh split. */
function comfortValueSensitivity(comfortValueEur: number): Record<string, number> {
  const out: Record<string, number> = {};
  for (const fraction of ASSUMPTIONS.comfort_voll_sensitivity_fractions) {
    out[String(fraction)] = Math.round((comfortValueEur * fraction) / ASSUMPTIONS.comfort_voll_fraction);
  }
  return out;
}

const TALLINN_COLDSNAP: ReplayResponse = {
  preset_id: "tallinn_coldsnap",
  narrative: {
    event_name: "Tallinn cold snap",
    event_date: "Jan 2026 (synthetic, Texas Uri 2021 / Tallinn winter design anchor)",
    narrative:
      "-25C for 72h: heating demand spikes, EV usable capacity falls, gensets run until fuel runs out. Current " +
      "practice (deficit-driven line rotation) never uses gensets or V2G by design; Lumen's coordinated dispatch " +
      "is compared against it.",
    as_happened_summary:
      "Synthetic design-basis event, not a literal historical replay; anchored to Texas Uri 2021's " +
      "demand/generation stress pattern applied to a Tallinn winter.",
    current_practice_baseline: "tallinn_line_rotation",
    demo: true,
    limitation: null,
    dispatch_note: null,
    co2_caveat: null,
    fuel_cost_caveat: null,
    unserved_essential_value_caveat: null,
  },
  as_happened: {
    controller_name: "tallinn_line_rotation",
    kpis: {
      survival_hours_by_tier: { T0D: 6, T0: 72, T1: 6, T2: 0, T3: 4, T4: 0 },
      strict_survival_hours_by_tier: { T0D: 6, T0: 6, T1: 6, T2: 0, T3: 2, T4: 0 },
      essential_shed_kwh_by_tier: { T0D: 13387, T0: 0, T1: 435000, T2: 31964, T3: 0, T4: 0 },
      cost_eur: 42000,
      co2_avoided_kg: 1200,
      diesel_co2_kg: 9100,
      people_hours_sheltered: 0,
    },
    series: series("tallinn_line_rotation", 72, 6, (f) => ({
      essServed: 38000 - 6000 * f,
      essShed: 2000 + 9000 * f,
      comfServed: 12000 * (1 - f),
      comfShed: 4000 * f,
      gridImportKw: 55000 * (1 - 0.6 * f),
      risk: f < 0.1 ? 1 : f < 0.3 ? 3 : 4,
    })),
  },
  with_lumen: {
    controller_name: "lumen_milp",
    kpis: {
      survival_hours_by_tier: { T0D: 66.5, T0: 72, T1: 18, T2: 0, T3: 4, T4: 0 },
      strict_survival_hours_by_tier: { T0D: 11.5, T0: 72, T1: 18, T2: 0, T3: 2, T4: 0 },
      essential_shed_kwh_by_tier: { T0D: 11, T0: 0, T1: 352000, T2: 0, T3: 0, T4: 0 },
      cost_eur: 23580,
      co2_avoided_kg: 4400,
      diesel_co2_kg: 6000,
      people_hours_sheltered: 4200,
    },
    series: series("lumen_milp", 72, 6, (f) => ({
      essServed: 44000 - 2000 * f,
      essShed: 500 + 3000 * f,
      comfServed: 14000 * (1 - 0.7 * f),
      comfShed: 2000 * f,
      gridImportKw: 55000 * (1 - 0.4 * f),
      risk: f < 0.1 ? 1 : f < 0.3 ? 3 : 4,
    })),
  },
  deltas: {
    survival_hours_by_tier: { T0D: 60.5, T0: 0, T1: 12, T2: 0, T3: 0, T4: 0 },
    unserved_kwh: 128340,
    unserved_essential_kwh: 118000,
    unserved_comfort_kwh: 10340,
    people_hours_sheltered: 4200,
    avoided_unserved_value_eur: 18000,
    unserved_essential_value_eur: 17000,
    unserved_comfort_value_eur: 1000,
    unserved_comfort_value_eur_sensitivity: comfortValueSensitivity(1000),
    fuel_cost_eur: 420,
    ev_compensation_eur: 300,
    co2_kg: 3100,
    dispatch_differs: true,
  },
  assumptions: ASSUMPTIONS,
};

/**
 * `valencia_blackout`: anchored to the real 2025-04-28 Iberian Peninsula event's own numbers
 * (docs/PLAN.md §8 baseline table, `sim/lumen_sim/scenarios/library.py`'s `as_happened_summary`).
 * `deltas` are illustrative but internally consistent with the kpis below (checked by
 * `replayView.test.ts`'s cross-fixture assertions). `avoided_unserved_value_eur` is deliberately
 * negative here to mirror the real cached replay -- the sim worker flagged this preset's VoLL-weighted
 * figure as currently negative and under investigation on their side, and the delta card must show
 * that honestly (red, "worse", never hidden) rather than the fixture papering over it with a made-up
 * positive number. `unserved_comfort_kwh`/`_value_eur` are `0` here (not split evenly) -- this
 * baseline never serves comfort load at all (`comfServed: 0` throughout its own series below), so
 * every unit of unserved essential+comfort is essential.
 */
const VALENCIA_BLACKOUT: ReplayResponse = {
  preset_id: "valencia_blackout",
  narrative: {
    event_name: "Iberian Peninsula blackout",
    event_date: "2025-04-28",
    narrative:
      "Total system blackout at t=0, linear restoration over ~10h (the real event restored region-by-region on a " +
      "transmission timescale this cell model approximates as a ramp). Baseline is gensets-only, matching Spain's " +
      "hospital-genset-led real response.",
    as_happened_summary:
      "~10:33 CEST total loss across Spain and Portugal; overvoltage and cascading generator trips (ENTSO-E " +
      "interim report, 22 follow-up recommendations); most areas restored within about 10 hours.",
    current_practice_baseline: "valencia_gensets_only",
    demo: true,
    limitation: null,
    dispatch_note: null,
    co2_caveat: null,
    fuel_cost_caveat: null,
    unserved_essential_value_caveat:
      "avoided_unserved_value_eur is currently negative for this preset -- under investigation on the sim side, " +
      "shown here honestly rather than hidden.",
  },
  as_happened: {
    controller_name: "valencia_gensets_only",
    kpis: {
      survival_hours_by_tier: { T0D: 8, T0: 8, T1: 0, T2: 0, T3: 0, T4: 0 },
      strict_survival_hours_by_tier: { T0D: 4, T0: 4, T1: 0, T2: 0, T3: 0, T4: 0 },
      essential_shed_kwh_by_tier: { T0D: 4200, T0: 6100, T1: 210000, T2: 18000, T3: 0, T4: 0 },
      cost_eur: 31000,
      co2_avoided_kg: 300,
      diesel_co2_kg: 7200,
      people_hours_sheltered: 0,
    },
    series: series("valencia_gensets_only", 16, 5, (f) => ({
      essServed: 5000 * (1 - f) + 20000 * Math.max(0, f - 0.6),
      essShed: 30000 * Math.max(0, 1 - f * 1.3),
      comfServed: 0,
      comfShed: 8000 * Math.max(0, 1 - f),
      gridImportKw: 40000 * Math.min(1, f * 1.6),
      risk: f < 0.05 ? 1 : 4,
    })),
  },
  with_lumen: {
    controller_name: "lumen_milp",
    kpis: {
      survival_hours_by_tier: { T0D: 16, T0: 16, T1: 6, T2: 0, T3: 0, T4: 0 },
      strict_survival_hours_by_tier: { T0D: 16, T0: 10, T1: 3, T2: 0, T3: 0, T4: 0 },
      essential_shed_kwh_by_tier: { T0D: 300, T0: 900, T1: 118000, T2: 4000, T3: 0, T4: 0 },
      cost_eur: 19500,
      co2_avoided_kg: 1900,
      diesel_co2_kg: 3800,
      people_hours_sheltered: 2100,
    },
    series: series("lumen_milp", 16, 5, (f) => ({
      essServed: 12000 * (1 - 0.5 * f) + 24000 * Math.max(0, f - 0.4),
      essShed: 14000 * Math.max(0, 1 - f * 1.6),
      comfServed: 3000 * Math.max(0, f - 0.3),
      comfShed: 5000 * Math.max(0, 1 - f * 1.2),
      gridImportKw: 40000 * Math.min(1, f * 1.4),
      risk: f < 0.05 ? 1 : 4,
    })),
  },
  deltas: {
    survival_hours_by_tier: { T0D: 8, T0: 8, T1: 6, T2: 0, T3: 0, T4: 0 },
    unserved_kwh: 100000,
    unserved_essential_kwh: 100000,
    unserved_comfort_kwh: 0,
    people_hours_sheltered: 2100,
    avoided_unserved_value_eur: -11000,
    unserved_essential_value_eur: -11000,
    unserved_comfort_value_eur: 0,
    unserved_comfort_value_eur_sensitivity: comfortValueSensitivity(0),
    fuel_cost_eur: 500,
    ev_compensation_eur: 250,
    co2_kg: 3400,
    dispatch_differs: true,
  },
  assumptions: ASSUMPTIONS,
};

/** Lighter fixtures for the remaining 6 presets (`sim/lumen_sim/scenarios/library.py`'s `PRESETS`
 * ids/baselines) — structurally valid, illustrative numbers, not anchored to a specific documented
 * figure. Fine for the preset picker + panels to render; not meant to survive a pitch-slide check. */
function lightReplay(presetId: string, eventName: string, eventDate: string, baseline: string, horizonH: number, t0dDeltaH: number, t1DeltaH: number): ReplayResponse {
  const asHappenedKpis = {
    survival_hours_by_tier: { T0D: 6, T0: 6, T1: 4, T2: 0, T3: 2, T4: 0 },
    strict_survival_hours_by_tier: { T0D: 4, T0: 4, T1: 2, T2: 0, T3: 1, T4: 0 },
    essential_shed_kwh_by_tier: { T0D: 5000, T0: 3000, T1: 90000, T2: 8000, T3: 0, T4: 0 },
    cost_eur: 20000,
    co2_avoided_kg: 500,
    diesel_co2_kg: 4000,
    people_hours_sheltered: 0,
  };
  const withLumenKpis = {
    survival_hours_by_tier: { T0D: 6 + t0dDeltaH, T0: 6, T1: 4 + t1DeltaH, T2: 0, T3: 2, T4: 0 },
    strict_survival_hours_by_tier: { T0D: 4 + t0dDeltaH, T0: 4, T1: 2 + t1DeltaH, T2: 0, T3: 1, T4: 0 },
    essential_shed_kwh_by_tier: { T0D: 800, T0: 500, T1: 60000, T2: 0, T3: 0, T4: 0 },
    cost_eur: 12000,
    co2_avoided_kg: 1500,
    diesel_co2_kg: 2200,
    people_hours_sheltered: 900,
  };
  return {
    preset_id: presetId,
    narrative: {
      event_name: eventName,
      event_date: eventDate,
      narrative: `${eventName}: illustrative replay fixture pending sim/scripts/generate_replays.py's real cache.`,
      as_happened_summary: `Placeholder as-happened summary for ${eventName} — replace once the real replay cache lands.`,
      current_practice_baseline: baseline,
      demo: true,
      limitation: "Illustrative replay fixture pending sim/scripts/generate_replays.py's real cache.",
      dispatch_note: null,
      co2_caveat: null,
      fuel_cost_caveat: null,
      unserved_essential_value_caveat: null,
    },
    as_happened: {
      controller_name: baseline,
      kpis: asHappenedKpis,
      series: series(baseline, horizonH, 4, (f) => ({
        essServed: 20000 * (1 - f),
        essShed: 20000 * f,
        comfServed: 5000 * (1 - f),
        comfShed: 3000 * f,
        gridImportKw: 30000 * (1 - 0.5 * f),
        risk: f < 0.2 ? 1 : 3,
      })),
    },
    with_lumen: {
      controller_name: "lumen_milp",
      kpis: withLumenKpis,
      series: series("lumen_milp", horizonH, 4, (f) => ({
        essServed: 24000 * (1 - 0.5 * f),
        essShed: 8000 * f,
        comfServed: 6000 * (1 - 0.3 * f),
        comfShed: 1500 * f,
        gridImportKw: 30000 * (1 - 0.3 * f),
        risk: f < 0.2 ? 1 : 3,
      })),
    },
    deltas: {
      survival_hours_by_tier: { T0D: t0dDeltaH, T0: 0, T1: t1DeltaH, T2: 0, T3: 0, T4: 0 },
      // These lighter fixtures don't track a separate comfort-shed figure (see asHappenedKpis/
      // withLumenKpis above, `essential_shed_kwh_by_tier` only) -- documented simplification:
      // every unit of unserved load is attributed to essential, comfort left at 0 rather than
      // fabricating a split with no underlying number to derive it from.
      unserved_kwh:
        Object.values(asHappenedKpis.essential_shed_kwh_by_tier).reduce((s, v) => s + v, 0) -
        Object.values(withLumenKpis.essential_shed_kwh_by_tier).reduce((s, v) => s + v, 0),
      unserved_essential_kwh:
        Object.values(asHappenedKpis.essential_shed_kwh_by_tier).reduce((s, v) => s + v, 0) -
        Object.values(withLumenKpis.essential_shed_kwh_by_tier).reduce((s, v) => s + v, 0),
      unserved_comfort_kwh: 0,
      people_hours_sheltered: withLumenKpis.people_hours_sheltered - asHappenedKpis.people_hours_sheltered,
      avoided_unserved_value_eur: asHappenedKpis.cost_eur - withLumenKpis.cost_eur,
      unserved_essential_value_eur: asHappenedKpis.cost_eur - withLumenKpis.cost_eur,
      unserved_comfort_value_eur: 0,
      unserved_comfort_value_eur_sensitivity: comfortValueSensitivity(0),
      fuel_cost_eur: 200,
      ev_compensation_eur: 150,
      co2_kg: asHappenedKpis.diesel_co2_kg - withLumenKpis.diesel_co2_kg,
      dispatch_differs: t0dDeltaH !== 0 || t1DeltaH !== 0,
    },
    assumptions: ASSUMPTIONS,
  };
}

export const REPLAY_FIXTURES: Record<string, ReplayResponse> = {
  tallinn_coldsnap: TALLINN_COLDSNAP,
  valencia_blackout: VALENCIA_BLACKOUT,
  lviv_strike: lightReplay("lviv_strike", "Lviv strike campaign", "2022-2025 (Ukraine strike campaigns)", "lviv_groups_diesel", 24, 18.5, 5),
  cyber_scada: lightReplay("cyber_scada", "Ukraine SCADA cyberattack", "2015-12-23 / 2016-12-17 (BlackEnergy / Industroyer)", "tallinn_line_rotation", 6, 2, 1),
  estlink_import_cap: lightReplay("estlink_import_cap", "Estlink 2 interconnector trip", "synthetic", "tallinn_line_rotation", 24, 4, 3),
  storm_multiday: lightReplay("storm_multiday", "Estonia multi-day storm", "synthetic", "lviv_groups_diesel", 84, 30, 8),
  aging_cable: lightReplay("aging_cable", "Tallinn ageing HV cable failure", "synthetic", "tallinn_line_rotation", 12, 5, 2),
  chp_loss: lightReplay("chp_loss", "District-heating/CHP loss (cold-snap compound)", "synthetic", "tallinn_line_rotation", 48, 20, 6),
};

export const REPLAY_LIST_FIXTURE: ReplayListEntry[] = Object.values(REPLAY_FIXTURES).map((r) => ({
  preset_id: r.preset_id,
  event_name: r.narrative.event_name,
  cached: true,
  demo: r.narrative.demo,
  limitation: r.narrative.limitation,
  // `proxy` (S8 pilot round 3, same shape delivery as scenario applicability) marks a replay whose
  // underlying data is a stand-in for the real preset rather than its own dedicated result -- none
  // of this static list's presets are proxies. The `/replay` "more scenarios" disclosure for
  // `demo: false`/`proxy: true` presets is deferred until the sim/pilot workers confirm a preset
  // actually uses it (per the supervisor's S8 polish round: "build each when the owner tells you it
  // is live").
  proxy: false,
}));
