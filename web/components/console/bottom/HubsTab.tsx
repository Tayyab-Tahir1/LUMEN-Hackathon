"use client";

import { useHubsQuery } from "@/lib/api/queriesS8/hubs";
import { hubAssignmentRows, poweredHubCount, totalCommittedKw } from "@/lib/console/hubsView";
import { Badge } from "@/components/ui/Badge";

/** "Hubs" emergency bottom tab (docs/briefs/S8-lumen-web.md item 4): resilience-hub mobile-EV
 * assignment table from `GET /runs/{id}/hubs` — powered state, assigned volunteer EVs, committed
 * kW/kWh, queue. Self-sufficient (calls its own query), so wiring it into `BottomTabs.tsx` is a
 * one-line add: `runId={runId}`. */
export function HubsTab({ runId }: { runId: string | null }) {
  const { data } = useHubsQuery(runId);

  if (!runId) {
    return <p className="p-3 text-[11.5px] text-console-ink-3">No run selected.</p>;
  }
  if (!data || data.hubs.length === 0) {
    return <p className="p-3 text-[11.5px] text-console-ink-3">No resilience hubs registered.</p>;
  }

  const rows = hubAssignmentRows(data.hubs);

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-2 p-3">
      <div className="flex items-center gap-4 text-[10.5px] text-console-ink-3">
        <span>
          {poweredHubCount(data.hubs)} / {data.hubs.length} hubs powered
        </span>
        <span className="font-mono-tabular">{totalCommittedKw(data.hubs).toFixed(1)} kW committed city-wide</span>
      </div>
      <table className="w-full border-collapse text-[11px]">
        <thead>
          <tr className="border-b border-console-line text-left text-[10px] uppercase text-console-ink-3">
            <th className="px-2 py-1.5 font-medium">Hub</th>
            <th className="px-2 py-1.5 font-medium">Tier</th>
            <th className="px-2 py-1.5 font-medium">State</th>
            <th className="px-2 py-1.5 text-right font-medium">Vehicles</th>
            <th className="px-2 py-1.5 text-right font-medium">kW</th>
            <th className="px-2 py-1.5 text-right font-medium">kWh</th>
            <th className="px-2 py-1.5 text-right font-medium">Queue</th>
          </tr>
        </thead>
        <tbody className="font-mono-tabular">
          {rows.map((r) => (
            <tr key={r.hubId} className="border-b border-console-line/60">
              <td className="px-2 py-1.5 text-console-ink">{r.name}</td>
              <td className="px-2 py-1.5 text-console-ink-2">{r.tier}</td>
              <td className="px-2 py-1.5">
                <Badge label={r.powered ? "Powered" : "Dark"} tone={r.powered ? "good" : "serious"} outline={false} />
              </td>
              <td className="px-2 py-1.5 text-right text-console-ink">{r.vehiclesAssigned}</td>
              <td className="px-2 py-1.5 text-right text-console-ink">{r.kwCommitted.toFixed(1)}</td>
              <td className="px-2 py-1.5 text-right text-console-ink-2">{r.kwhCommitted.toFixed(1)}</td>
              <td className="px-2 py-1.5 text-right text-console-ink-2">{r.queueLength || "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
