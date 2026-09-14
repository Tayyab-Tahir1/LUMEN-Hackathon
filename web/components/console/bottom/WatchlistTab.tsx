import type { WatchlistRow } from "@/lib/console/watchlist";
import { severityLabel } from "@/lib/console/watchlist";

const DOT_CLASS = ["bg-status-good", "bg-status-good", "bg-status-warn", "bg-status-serious", "bg-status-crit"];

/** Normal-mode "Watchlist" tab — see watchlist.ts's docstring for why threshold/lead columns aren't
 * shown: the API exposes a severity ordinal per signal, not the underlying value/threshold/lead. */
export function WatchlistTab({ rows }: { rows: WatchlistRow[] }) {
  if (rows.length === 0) {
    return <p className="p-3 text-[11.5px] text-console-ink-3">No precursor signals reported for this scenario.</p>;
  }
  return (
    <table className="w-full border-collapse text-[11px]">
      <thead>
        <tr className="border-b border-console-line text-left text-[10px] text-console-ink-3 uppercase">
          <th className="px-3 py-1.5 font-medium">Signal</th>
          <th className="px-3 py-1.5 font-medium">Severity</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.signalId} className="border-b border-console-line/60">
            <td className="px-3 py-1.5 text-console-ink">{r.signalId.replace(/_/g, " ")}</td>
            <td className="px-3 py-1.5">
              <span className="inline-flex items-center gap-1.5">
                <span className={`h-2 w-2 rounded-full ${DOT_CLASS[Math.min(4, Math.round(r.severity))]}`} />
                <span className="text-console-ink-2">{severityLabel(r.severity)}</span>
              </span>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
