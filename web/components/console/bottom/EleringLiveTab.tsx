"use client";

import { Stat } from "@/components/ui/Stat";
import { useGridLiveQuery } from "@/lib/api/queries";
import { formatHz, formatMw } from "@/lib/format";

/** Normal-mode "Elering live" tab: the committed Elering system+price snapshot (`GET /grid/live` —
 * docs/API.md's "Snapshots vs live": no `?live=true` here, matching every other client's convention
 * of reading the safe, offline-friendly committed snapshot rather than hitting the real feed). */
export function EleringLiveTab() {
  const { data, isLoading } = useGridLiveQuery();
  if (isLoading || !data) {
    return <p className="p-3 text-[11.5px] text-console-ink-3">Loading Elering snapshot…</p>;
  }
  return (
    <div className="grid grid-cols-5 gap-4 p-3">
      <Stat label="Frequency" value={formatHz(data.frequency_hz)} tone={Math.abs(data.frequency_hz - 50) > 0.1 ? "warn" : "good"} />
      <Stat label="Production" value={formatMw(data.production_mw * 1000)} />
      <Stat label="Consumption" value={formatMw(data.consumption_mw * 1000)} />
      <Stat label="Balance" value={formatMw(data.balance_mw * 1000)} tone={data.balance_mw < 0 ? "serious" : "default"} />
      <Stat label="NPS price" value={data.nps_price_eur_per_mwh != null ? `${data.nps_price_eur_per_mwh.toFixed(1)} €/MWh` : "—"} />
    </div>
  );
}
