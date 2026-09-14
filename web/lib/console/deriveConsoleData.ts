import type { TickRecord } from "@/lib/store/ringBuffer";
import { TIER_ORDER } from "@/lib/colors";
import type { SurvivalRunwayRow } from "@/components/charts/SurvivalRunwayChart";
import type { CapacityRunwayPoint } from "@/components/charts/CapacityRunwayChart";
import type { SourceRow } from "@/components/console/SourceRows";
import { defaultSourceRows } from "@/components/console/SourceRows";
import { capacityRunwaySelector, survivalHoursFromBufferedTicks } from "@/lib/store/selectors";
import { asNumberRecord } from "@/lib/api/guards";
import type { components } from "@/lib/api/types";

type DerInventoryResponse = components["schemas"]["DerInventoryResponse"];

const TICK_HOURS = 0.25;
/** A server-reported survival hour within this of the run's own horizon means "never breached" (the
 * server's `survival_hours` clamps a `None` first-shed-tick to `n_ticks * TICK_HOURS` — see
 * `engine/kpi.py`'s `survival_hours` — so it's indistinguishable from a breach on the very last tick,
 * and is reported as a lower bound either way). */
const NEVER_BREACHED_EPSILON_H = 1e-6;

/**
 * Survival-runway rows. While the run is still going, derives each tier's survival horizon from the
 * buffered ticks (`survivalHoursFromBufferedTicks` — first tick a tier's essential shed breaches the
 * noise floor). Once the run has completed, prefers the server's `kpis.survival_hours_by_tier` /
 * `strict_survival_hours_by_tier` — the authoritative, full-horizon number — over the buffered-tick
 * estimate. `strict_survival_hours_by_tier` is the "Lumen" bar (the addendum's "strict" rule); a true
 * site-local baseline bar needs the S8 compare endpoint and stays 0 ("—" in the chart) until then.
 *
 * A tier that hasn't breached is never shown as a hard, settled number (S5 round-3 fix): it reads
 * "≥ N h" where N is this run's own horizon once the run has completed without a breach, or "≥ <hours
 * streamed so far> h" — growing tick by tick — while still streaming. Only an actual observed breach
 * (buffered) or a real sub-horizon server value renders as a hard "N h".
 */
export function survivalRowsFromKpis(
  kpis: Record<string, unknown> | null | undefined,
  horizonHours: number,
  bufferedTicks: TickRecord[],
  runCompleted: boolean,
): SurvivalRunwayRow[] {
  const serverStrict = asNumberRecord(kpis?.strict_survival_hours_by_tier);
  const bufferedHours = survivalHoursFromBufferedTicks(bufferedTicks);
  const lastTick = bufferedTicks.at(-1);
  const streamedHours = lastTick ? lastTick.tick * TICK_HOURS : 0;

  return TIER_ORDER.map((tier) => {
    if (runCompleted && tier in serverStrict) {
      const hours = serverStrict[tier];
      const neverBreached = hours >= horizonHours - NEVER_BREACHED_EPSILON_H;
      return {
        tier,
        lumenHours: hours,
        baselineHours: 0, // site-local baseline: needs the S8 compare endpoint, not available yet
        maxHours: horizonHours,
        isLowerBound: neverBreached,
        note: `${neverBreached ? "≥ " : ""}${Math.round(hours)} h vs —`,
      };
    }
    const breachedHours = bufferedHours[tier];
    if (breachedHours !== undefined) {
      return {
        tier,
        lumenHours: breachedHours,
        baselineHours: 0,
        maxHours: horizonHours,
        note: `${Math.round(breachedHours)} h vs —`,
      };
    }
    return {
      tier,
      lumenHours: streamedHours,
      baselineHours: 0,
      maxHours: horizonHours,
      isLowerBound: true,
      note: `≥ ${Math.round(streamedHours)} h vs —`,
    };
  });
}

/** Capacity-runway series built from the buffered ticks streamed so far (kW -> MW). */
export function capacityRunwayFromBuffer(ticks: TickRecord[], ders?: DerInventoryResponse): CapacityRunwayPoint[] {
  return capacityRunwaySelector(ticks, ders).map((p) => ({
    hour: p.hour,
    totalAvailableMw: p.totalAvailableKw / 1000,
    essentialDemandMw: p.essentialDemandKw / 1000,
  }));
}

// `fleet_type` (private/bus/van/taxi) isn't on `DerAssetRecord` — every EV cluster looks the same to
// the web client regardless of fleet — so "Buses" and "Taxi / car-share" can't be split out from
// "Private EVs" without double-counting/duplicating the same total under three labels (a bug this fix
// round also caught). They render "—" until a fleet_type field is exposed. PV isn't a DER `kind` the
// API returns at all (`"ev_cluster" | "battery" | "genset"` only), so it renders "—" too, rather than
// silently reusing the genset total under a second label.
const KIND_BY_LABEL: Record<string, string | null> = {
  "Private EVs": "ev_cluster",
  Buses: null,
  "Taxi / car-share": null,
  Batteries: "battery",
  Gensets: "genset",
  PV: null,
};

/** Per-source rows: history sparkline + latest kW, from the DER records seen across buffered ticks. */
export function sourceRowsFromBuffer(ticks: TickRecord[]): SourceRow[] {
  return defaultSourceRows().map(({ label, color }) => {
    const kind = KIND_BY_LABEL[label];
    const history = kind
      ? ticks.map((t) => t.der.filter((d) => d.kind === kind).reduce((s, d) => s + (d.produced_kw ?? 0), 0))
      : [];
    const nowKw = history.at(-1) ?? 0;
    const gwh72h = (history.reduce((s, v) => s + v, 0) * 0.25) / 1_000_000;
    return { label, color, nowKw, gwh72h, history, notExposed: kind === null };
  });
}
