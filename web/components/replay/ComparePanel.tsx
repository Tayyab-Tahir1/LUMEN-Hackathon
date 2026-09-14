import { Panel } from "@/components/ui/Panel";
import type { ControllerSummary } from "@/lib/console/compareView";
import { formatHours, formatKwh } from "@/lib/format";
import { TIER_ORDER } from "@/lib/colors";

/** One synced panel of the replay compare shell — current practice or Lumen, same layout so the two
 * read side by side (docs/briefs/S6-lumen-web.md item 7: "two synced panels ... data only"). */
export function ComparePanel({ title, summary }: { title: string; summary: ControllerSummary | null }) {
  return (
    <Panel title={title} bodyClassName="flex flex-col gap-3 p-3 text-[11.5px]">
      {!summary ? (
        <p className="text-console-ink-3">Waiting for this controller&rsquo;s result…</p>
      ) : (
        <>
          <table className="w-full border-collapse">
            <thead>
              <tr className="border-b border-console-line text-left text-[10px] text-console-ink-3 uppercase">
                <th className="py-1 font-medium">Tier</th>
                <th className="py-1 font-medium">Survival</th>
                <th className="py-1 font-medium">Strict</th>
              </tr>
            </thead>
            <tbody>
              {TIER_ORDER.map((tier) => (
                <tr key={tier} className="border-b border-console-line/60">
                  <td className="py-1 text-console-ink">{tier}</td>
                  <td className="py-1 font-mono-tabular text-console-ink-2">{formatHours(summary.survivalHoursByTier[tier])}</td>
                  <td className="py-1 font-mono-tabular text-console-ink-2">{formatHours(summary.strictSurvivalHoursByTier[tier])}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="flex items-baseline justify-between">
            <span className="text-console-ink-3">Unserved essential</span>
            <span className="font-mono-tabular text-console-ink">{formatKwh(summary.totalEssentialShedKwh)}</span>
          </div>
          <div className="flex items-baseline justify-between">
            <span className="text-console-ink-3">Cost</span>
            <span className="font-mono-tabular text-console-ink">{summary.costEur != null ? `€${Math.round(summary.costEur).toLocaleString("en-US")}` : "—"}</span>
          </div>
          <div className="flex items-baseline justify-between">
            <span className="text-console-ink-3">CO₂ avoided (net) / diesel (gross)</span>
            <span className="font-mono-tabular text-console-ink">
              {summary.co2AvoidedKg != null ? `${Math.round(summary.co2AvoidedKg)} kg` : "—"} / {summary.dieselCo2Kg != null ? `${Math.round(summary.dieselCo2Kg)} kg` : "—"}
            </span>
          </div>
        </>
      )}
    </Panel>
  );
}
