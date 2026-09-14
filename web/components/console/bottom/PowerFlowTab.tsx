import type { DistrictPowerflowRow } from "@/lib/console/dispatchTable";
import { formatKvDeviation, MV_NOMINAL_KV } from "@/lib/console/telemetry";

interface PowerFlowTabProps {
  rows: DistrictPowerflowRow[];
  violations: string[];
  converged: boolean | undefined;
}

/** "Power flow" bottom tab: pandapower voltages per district, violations flagged (docs/briefs/
 * S6-lumen-web.md item 3). See docs/API.md's "Known limitations" — this is a sanity-check network
 * built from district membership, not the engine's own routing graph. */
export function PowerFlowTab({ rows, violations, converged }: PowerFlowTabProps) {
  if (converged === undefined) {
    return <p className="p-3 text-[11.5px] text-console-ink-3">No powerflow result for this tick yet.</p>;
  }
  return (
    <div className="flex h-full flex-col overflow-auto">
      {!converged && <p className="px-3 pt-2 text-status-crit">Load flow did not converge at this tick.</p>}
      <table className="w-full border-collapse text-[11px]">
        <thead>
          <tr className="border-b border-console-line text-left text-[10px] text-console-ink-3 uppercase">
            <th className="px-3 py-1.5 font-medium">District</th>
            <th className="px-3 py-1.5 font-medium">Cells</th>
            <th className="px-3 py-1.5 font-medium">Min voltage</th>
            <th className="px-3 py-1.5 font-medium">Max voltage</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.districtId} className="border-b border-console-line/60">
              <td className="px-3 py-1.5 text-console-ink">{r.districtId}</td>
              <td className="px-3 py-1.5 font-mono-tabular text-console-ink-2">{r.cellCount}</td>
              <td className={`px-3 py-1.5 font-mono-tabular ${r.minPu < 0.9 ? "text-status-crit" : "text-console-ink-2"}`}>{formatKvDeviation(r.minPu, MV_NOMINAL_KV)}</td>
              <td className={`px-3 py-1.5 font-mono-tabular ${r.maxPu > 1.1 ? "text-status-crit" : "text-console-ink-2"}`}>{formatKvDeviation(r.maxPu, MV_NOMINAL_KV)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {violations.length > 0 && (
        <div className="border-t border-console-line px-3 py-2">
          <div className="mb-1 text-[10px] uppercase tracking-wide text-status-serious">Violations</div>
          <ul className="flex flex-col gap-0.5 text-console-ink-2">
            {violations.map((v, i) => (
              <li key={i}>· {v}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
