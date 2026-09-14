import { asNumberRecord } from "@/lib/api/guards";
import { formatHours } from "@/lib/format";
import { TIER_ORDER } from "@/lib/colors";

export interface ControllerSummary {
  controllerName: string;
  survivalHoursByTier: Record<string, number>;
  strictSurvivalHoursByTier: Record<string, number>;
  essentialShedKwhByTier: Record<string, number>;
  totalEssentialShedKwh: number;
  costEur: number | null;
  co2AvoidedKg: number | null;
  dieselCo2Kg: number | null;
}

function asNumberOrNull(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

/**
 * Replay compare shell (docs/briefs/S6-lumen-web.md item 7): each `/compare` result is one
 * controller's full `compute_kpis` JSON blob (`Record<string, unknown>` on the wire, same as a run's
 * own `kpis` field) — this picks out and narrows the handful of fields the two comparison panels show,
 * the same `asNumberRecord` boundary-guard convention as `deriveConsoleData.ts`'s survival rows.
 */
export function summarizeControllerKpis(controllerName: string, kpis: unknown): ControllerSummary {
  const record = typeof kpis === "object" && kpis !== null ? (kpis as Record<string, unknown>) : {};
  const essentialShedKwhByTier = asNumberRecord(record.essential_shed_kwh_by_tier);
  return {
    controllerName,
    survivalHoursByTier: asNumberRecord(record.survival_hours_by_tier),
    strictSurvivalHoursByTier: asNumberRecord(record.strict_survival_hours_by_tier),
    essentialShedKwhByTier,
    totalEssentialShedKwh: Object.values(essentialShedKwhByTier).reduce((s, v) => s + v, 0),
    costEur: asNumberOrNull(record.cost_eur),
    co2AvoidedKg: asNumberOrNull(record.co2_avoided_kg),
    dieselCo2Kg: asNumberOrNull(record.diesel_co2_kg),
  };
}

export interface CompareDeltaRow {
  label: string;
  baseline: string;
  lumen: string;
  delta: string;
  /** "better" colors the delta as an improvement, "worse" as a regression, "same" stays neutral —
   * an exact tie is not a regression and must not read as one. */
  improved: "better" | "same" | "worse";
}

function formatMwhValue(kwh: number): string {
  return `${(kwh / 1000).toLocaleString("en-US", { maximumFractionDigits: 1 })} MWh`;
}

/**
 * Replay compare's KPI columns (S6 fix round item 9, PLAN §8 "replay compare"): strict survival per
 * tier and total unserved essential, baseline vs Lumen side by side with the delta — more survival
 * hours is an improvement, less unserved energy is an improvement.
 */
export function compareDeltaRows(baseline: ControllerSummary | null, lumen: ControllerSummary | null): CompareDeltaRow[] {
  if (!baseline || !lumen) return [];
  const tierRows: CompareDeltaRow[] = TIER_ORDER.map((tier) => {
    const b = baseline.strictSurvivalHoursByTier[tier] ?? 0;
    const l = lumen.strictSurvivalHoursByTier[tier] ?? 0;
    const delta = l - b;
    return {
      label: `Strict survival · ${tier}`,
      baseline: formatHours(b),
      lumen: formatHours(l),
      delta: `${delta >= 0 ? "+" : ""}${Math.round(delta)} h`,
      improved: delta > 0 ? "better" : delta < 0 ? "worse" : "same",
    };
  });
  const unservedDelta = lumen.totalEssentialShedKwh - baseline.totalEssentialShedKwh;
  const unservedRow: CompareDeltaRow = {
    label: "Unserved essential",
    baseline: formatMwhValue(baseline.totalEssentialShedKwh),
    lumen: formatMwhValue(lumen.totalEssentialShedKwh),
    delta: `${unservedDelta >= 0 ? "+" : ""}${(unservedDelta / 1000).toFixed(1)} MWh`,
    improved: unservedDelta < 0 ? "better" : unservedDelta > 0 ? "worse" : "same",
  };
  return [...tierRows, unservedRow];
}

/** `/compare/{id}`'s `results` is `{controller_name: kpis}` — this turns it into the ordered pair the
 * two synced panels render, current-practice baseline on the left, Lumen on the right. */
export function summariesForCompare(
  results: Record<string, unknown> | null | undefined,
  baselineController: string,
  lumenController = "lumen_milp",
): { baseline: ControllerSummary | null; lumen: ControllerSummary | null } {
  if (!results) return { baseline: null, lumen: null };
  const baselineKpis = results[baselineController];
  const lumenKpis = results[lumenController];
  return {
    baseline: baselineKpis !== undefined ? summarizeControllerKpis(baselineController, baselineKpis) : null,
    lumen: lumenKpis !== undefined ? summarizeControllerKpis(lumenController, lumenKpis) : null,
  };
}
