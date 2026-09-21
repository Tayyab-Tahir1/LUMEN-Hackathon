import type { EverydayExtras } from "@/lib/api/fixtures/s8/everyday";
import { EVERYDAY_EXTRAS_FIXTURE_NO_PV, EVERYDAY_EXTRAS_FIXTURE_PV } from "@/lib/api/fixtures/s8/everyday";

function isWeekOnWeek(v: unknown): v is EverydayExtras["week_on_week"] {
  return (
    typeof v === "object" &&
    v !== null &&
    typeof (v as Record<string, unknown>).this_week_kwh === "number" &&
    typeof (v as Record<string, unknown>).last_week_kwh === "number" &&
    typeof (v as Record<string, unknown>).delta_pct === "number"
  );
}

/**
 * Resolves the three S8-only everyday-mode fields, preferring a live response's own values when
 * present and falling back to the documented fixture otherwise. Pure function, not a query hook —
 * `GET /consumers/{persona}`'s generated `ConsumerPersonaResponse` doesn't carry these fields yet
 * (contract published in docs/API.md, not live on port 8000), so `raw` is untyped: pass the raw
 * response object once a caller has one (e.g. `useConsumerPersonaQuery`'s `data` in
 * `lib/citizen/useCitizenHome.ts`) and this starts reading real numbers with no code change here.
 * Today nothing passes `raw`, so this always returns the fixture — that's the intended bootstrap
 * behaviour, not a bug.
 */
export function resolveEverydayExtras(hasPv: boolean, raw?: Record<string, unknown> | null): EverydayExtras {
  const fixture = hasPv ? EVERYDAY_EXTRAS_FIXTURE_PV : EVERYDAY_EXTRAS_FIXTURE_NO_PV;
  if (!raw) return fixture;

  const carbon = raw.carbon_g_per_kwh_by_hour;
  const pv = raw.pv_forecast_kw;
  const weekOnWeek = raw.week_on_week;

  return {
    carbon_g_per_kwh_by_hour: Array.isArray(carbon) ? (carbon as number[]) : fixture.carbon_g_per_kwh_by_hour,
    pv_forecast_kw: hasPv ? (Array.isArray(pv) ? (pv as number[]) : fixture.pv_forecast_kw) : null,
    week_on_week: isWeekOnWeek(weekOnWeek) ? weekOnWeek : fixture.week_on_week,
  };
}
