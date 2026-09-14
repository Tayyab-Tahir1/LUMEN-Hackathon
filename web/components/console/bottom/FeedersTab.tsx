import type { LineLoadingRow } from "@/lib/console/telemetry";
import { formatLoadingPct } from "@/lib/console/telemetry";

/** "Feeders · pandapower" bottom tab: every in-service line's loading, worst first. */
export function FeedersTab({ rows }: { rows: LineLoadingRow[] }) {
  if (rows.length === 0) {
    return <p className="p-3 text-[11.5px] text-console-ink-3">No powerflow result for this tick yet.</p>;
  }
  return (
    <table className="w-full border-collapse text-[11px]">
      <thead>
        <tr className="border-b border-console-line text-left text-[10px] text-console-ink-3 uppercase">
          <th className="px-3 py-1.5 font-medium">Line</th>
          <th className="px-3 py-1.5 font-medium">Loading</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.name} className="border-b border-console-line/60">
            <td className="px-3 py-1.5 font-mono-tabular text-console-ink-2">{r.name}</td>
            <td className={`px-3 py-1.5 font-mono-tabular ${r.violated ? "text-status-crit" : "text-console-ink"}`}>{formatLoadingPct(r.loadingPct)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
