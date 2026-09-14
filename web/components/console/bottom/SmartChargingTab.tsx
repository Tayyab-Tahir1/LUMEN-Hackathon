import type { TickRecord } from "@/lib/store/ringBuffer";
import { formatKw } from "@/lib/format";

/** Normal-mode "Smart charging" tab: live charger commands (`TickRecord.charger_commands` — OCPP-
 * shaped, per docs/PROGRESS.md's S2 entry) — status/connected/setpoint per charger this tick. */
export function SmartChargingTab({ tick }: { tick: TickRecord | undefined }) {
  const rows = tick?.charger_commands ?? [];
  if (rows.length === 0) {
    return <p className="p-3 text-[11.5px] text-console-ink-3">No charger commands at the current tick.</p>;
  }
  return (
    <table className="w-full border-collapse text-[11px]">
      <thead>
        <tr className="border-b border-console-line text-left text-[10px] text-console-ink-3 uppercase">
          <th className="px-3 py-1.5 font-medium">Charger</th>
          <th className="px-3 py-1.5 font-medium">Cluster</th>
          <th className="px-3 py-1.5 font-medium">Cell</th>
          <th className="px-3 py-1.5 font-medium">Status</th>
          <th className="px-3 py-1.5 font-medium">Connected</th>
          <th className="px-3 py-1.5 font-medium">Setpoint</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.charger_id} className="border-b border-console-line/60">
            <td className="px-3 py-1.5 font-mono-tabular text-console-ink-2">{r.charger_id}</td>
            <td className="px-3 py-1.5 font-mono-tabular text-console-ink-2">{r.cluster_id}</td>
            <td className="px-3 py-1.5 font-mono-tabular text-console-ink-2">{r.cell_id}</td>
            <td className="px-3 py-1.5 text-console-ink">{r.status}</td>
            <td className={`px-3 py-1.5 ${r.connected ? "text-status-good" : "text-console-ink-3"}`}>{r.connected ? "yes" : "no"}</td>
            <td className="px-3 py-1.5 font-mono-tabular text-console-ink-2">{formatKw(r.setpoint_kw)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
