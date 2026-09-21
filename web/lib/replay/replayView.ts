import { TIER_ORDER } from "@/lib/colors";
import { summarizeControllerKpis } from "@/lib/console/compareView";
import type { SurvivalRunwayRow } from "@/components/charts/SurvivalRunwayChart";
import type { CapacityRunwayPoint } from "@/lib/charts/capacityRunwayBands";
import type { ReplayControllerResult, ReplayDeltas, ReplayNarrative, ReplaySeriesPoint } from "@/lib/api/fixtures/s8/replays";

const TIER_DISPLAY: Record<string, string> = { T0D: "T0-D", T0: "T0", T1: "T1", T2: "T2", T3: "T3", T4: "T4" };

export interface DeltaCardText {
  /** The card's headline (supervisor correction, second round): survival hours is a step function
   * on a materiality threshold -- `storm_multiday`'s T0-D figure jumped 5.75h -> 84h from a
   * re-tiering that barely moved the physical shortfall, so it cannot be the lead number on a
   * slide. Essential MWh served is smooth and monotonic in the underlying dispatch, so it leads
   * instead; survival moves to a supporting-detail line below. Keyed on `unserved_essential_kwh`,
   * not the combined `unserved_kwh` (first round's fix): a preset where Lumen trades comfort for
   * essential load has a negative combined total despite a correct priority decision. `as_happened
   * - with_lumen`, positive = Lumen serves more essential load (good). */
  essentialServed: { text: string; isNegative: boolean };
  /** Supporting detail, not the headline (see `essentialServed`) -- same "+X h TIER · +Y h T0-D"
   * composition as before. */
  survival: string;
  /** Supporting-detail line reporting the comfort-kWh side of the essential/comfort split -- `null`
   * when the comfort delta is exactly zero (nothing to report). When comfort got worse while
   * essential improved, this is framed as a trade ("traded for essential") rather than a bare
   * "worse", since that's what actually happened; if comfort got worse alongside essential, no
   * trade framing is implied. */
  comfortUnserved: string | null;
  /** `null` when both arms recorded zero people-hours sheltered -- e.g. Tallinn's map data has no
   * shelter-tagged buildings, so a printed "0 people-hours sheltered" would read as a Lumen result
   * rather than the data gap it actually is (supervisor follow-up, pitch-slide PNG honesty). */
  sheltered: string | null;
  /** VoLL-weighted avoided-value delta for the ESSENTIAL split specifically (`unserved_essential_
   * value_eur`), not the combined `avoided_unserved_value_eur` (second-round correction, same
   * essential-first framing as `essentialServed`) -- shown honestly even when negative rather than
   * hidden from the slide. */
  avoidedEssentialValue: { text: string; isNegative: boolean };
}

function peopleHoursShelteredFromKpis(kpis: unknown): number {
  const record = typeof kpis === "object" && kpis !== null ? (kpis as Record<string, unknown>) : {};
  const value = record.people_hours_sheltered;
  return typeof value === "number" && Number.isFinite(value) ? value : 0;
}

function formatAvoidedEssentialValue(eur: number): { text: string; isNegative: boolean } {
  const isNegative = eur < 0;
  const sign = isNegative ? "−" : "+";
  const magnitude = Math.round(Math.abs(eur)).toLocaleString("en-US");
  const base = `${sign}€${magnitude} avoided essential value`;
  return { text: isNegative ? `${base} — worse` : base, isNegative };
}

function formatEssentialServed(unservedEssentialMwh: number): { text: string; isNegative: boolean } {
  const isNegative = unservedEssentialMwh < 0;
  const magnitude = Math.abs(unservedEssentialMwh).toFixed(1);
  return {
    text: isNegative ? `−${magnitude} MWh essential load served — worse` : `+${magnitude} MWh essential load served`,
    isNegative,
  };
}

/**
 * Comfort-kWh secondary line (supervisor correction): comfort getting worse while essential
 * improves is a deliberate trade the MILP made, not a Lumen shortcoming, so it reads "traded for
 * essential" rather than "worse" in that specific case. If comfort got worse and essential did NOT
 * improve, there's no trade to point to -- it's shown plainly instead.
 */
function formatComfortLine(unservedComfortMwh: number, essentialIsNegative: boolean): string | null {
  if (unservedComfortMwh === 0) return null;
  const magnitude = Math.abs(unservedComfortMwh).toFixed(1);
  if (unservedComfortMwh > 0) return `−${magnitude} MWh comfort unserved`;
  return essentialIsNegative ? `comfort load shed: +${magnitude} MWh — worse` : `comfort load shed: +${magnitude} MWh, traded for essential`;
}

/**
 * The replay view's headline delta card, per docs/briefs/S8-lumen-web.md item 1: "+X h T0 survival,
 * -Y MWh unserved, Z people-hours sheltered". The brief's own example names "T0", but the tier with
 * the actual biggest survival-hours gain varies per preset (T0-D in the coldsnap fixture, 60.5h vs
 * T0's 0h) -- hardcoding "T0" would print a misleadingly small or zero headline on presets where a
 * different tier is where Lumen's advantage actually shows up, so this picks whichever tier has the
 * largest delta and names it. Since T0-D (dialysis/ventilators) always outranks every other tier in
 * priority, when a different tier leads the headline still appends T0-D's own delta ("+66 h T0 ·
 * +26.8 h T0-D survival") so the slide never implies T0-D was neglected just because it wasn't the
 * single biggest number.
 *
 * `asHappenedKpis`/`withLumenKpis` are the two arms' raw `kpis` blobs (same shape as
 * `ReplayControllerResult.kpis`) -- needed only to decide whether the sheltered line is a real zero
 * result or a data gap; `summarizeControllerKpis` isn't reused here since it doesn't carry
 * `people_hours_sheltered`.
 */
export function deltaCardText(
  deltas: Pick<
    ReplayDeltas,
    "survival_hours_by_tier" | "unserved_essential_kwh" | "unserved_comfort_kwh" | "people_hours_sheltered" | "unserved_essential_value_eur"
  >,
  asHappenedKpis: unknown,
  withLumenKpis: unknown,
): DeltaCardText {
  let bestTier = TIER_ORDER[0] as string;
  let bestHours = -Infinity;
  for (const [tier, hours] of Object.entries(deltas.survival_hours_by_tier)) {
    if (hours > bestHours) {
      bestHours = hours;
      bestTier = tier;
    }
  }
  if (bestHours === -Infinity) bestHours = 0;

  let survival = `+${Math.round(bestHours)} h ${TIER_DISPLAY[bestTier] ?? bestTier}`;
  if (bestTier !== "T0D") {
    const t0dHours = deltas.survival_hours_by_tier.T0D ?? 0;
    survival += ` · +${t0dHours.toFixed(1)} h T0-D`;
  }
  survival += " survival";

  const unservedEssentialMwh = deltas.unserved_essential_kwh / 1000;
  const unservedComfortMwh = deltas.unserved_comfort_kwh / 1000;
  const shelteredIsDataGap = peopleHoursShelteredFromKpis(asHappenedKpis) === 0 && peopleHoursShelteredFromKpis(withLumenKpis) === 0;
  const essentialServed = formatEssentialServed(unservedEssentialMwh);

  return {
    essentialServed,
    survival,
    comfortUnserved: formatComfortLine(unservedComfortMwh, essentialServed.isNegative),
    sheltered: shelteredIsDataGap ? null : `${Math.round(deltas.people_hours_sheltered).toLocaleString("en-US")} people-hours sheltered`,
    avoidedEssentialValue: formatAvoidedEssentialValue(deltas.unserved_essential_value_eur),
  };
}

/**
 * Per-tier survival-runway rows for the replay's two synced panels, reusing the existing
 * `SurvivalRunwayChart` (fixed T0-D..T4 categorical order, one axis, Lumen vs baseline outline) --
 * same shape the console's own live survival runway builds, so the replay view and the console read
 * as one visual system per docs/design/README.md's chart rules.
 */
export function survivalRunwayRows(asHappened: ReplayControllerResult, withLumen: ReplayControllerResult, horizonHours: number): SurvivalRunwayRow[] {
  const baseline = summarizeControllerKpis(asHappened.controller_name, asHappened.kpis);
  const lumen = summarizeControllerKpis(withLumen.controller_name, withLumen.kpis);
  return TIER_ORDER.map((tier) => {
    const lumenHours = lumen.survivalHoursByTier[tier] ?? 0;
    return {
      tier,
      lumenHours,
      baselineHours: baseline.survivalHoursByTier[tier] ?? 0,
      maxHours: horizonHours,
      isLowerBound: lumenHours >= horizonHours,
    };
  });
}

/**
 * Maps a replay's compact per-tick series (city totals only, no per-source breakdown -- see
 * replays.ts's type doc) onto the console's `CapacityRunwayChart` shape. `totalAvailableMw` is
 * approximated as everything actually flowing (served essential + served comfort + grid import)
 * rather than the console's true DER-capacity figure, which the compact series doesn't carry --
 * documented simplification, good enough to show the same served-vs-demand shape over the horizon.
 */
export function seriesToCapacityPoints(series: ReplaySeriesPoint[]): CapacityRunwayPoint[] {
  return series.map((p) => ({
    hour: p.tick / 4,
    totalAvailableMw: (p.essential_served_kw + p.comfort_served_kw + p.grid_import_kw) / 1000,
    essentialDemandMw: (p.essential_served_kw + p.essential_shed_kw) / 1000,
  }));
}

/** The narrative strip's cited source line: event date + the anchor real-event summary. */
export function narrativeSourceLine(narrative: ReplayNarrative): string {
  return `${narrative.event_date} — ${narrative.as_happened_summary}`;
}
