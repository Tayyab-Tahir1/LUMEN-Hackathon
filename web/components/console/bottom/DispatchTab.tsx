import { groupDispatchRowsByIsland, type DispatchRow } from "@/lib/console/dispatchTable";
import { formatKw, formatSignedKw } from "@/lib/format";

/** Dispatch bottom tab (S6 fix round item 7): grouped by island, each asset sorted worst-first by
 * |applied|, with a per-island total row (planned, applied, Δ). */
export function DispatchTab({ rows }: { rows: DispatchRow[] }) {
  if (rows.length === 0) {
    return <p className="p-3 text-[11.5px] text-console-ink-3">No dispatched DER assets at the current tick.</p>;
  }
  const groups = groupDispatchRowsByIsland(rows);
  return (
    <table className="w-full border-collapse text-[11px]">
      <thead>
        <tr className="border-b border-console-line text-left text-[10px] text-console-ink-3 uppercase">
          <th className="px-3 py-1.5 font-medium">Asset</th>
          <th className="px-3 py-1.5 font-medium">Cell</th>
          <th className="px-3 py-1.5 font-medium">Kind</th>
          <th className="px-3 py-1.5 font-medium">Planned</th>
          <th className="px-3 py-1.5 font-medium">Applied</th>
          <th className="px-3 py-1.5 font-medium">Δ</th>
        </tr>
      </thead>
      {groups.map((group) => (
        <tbody key={group.islandLabel}>
          <tr className="border-b border-console-line bg-console-panel-2/60">
            <td colSpan={3} className="px-3 py-1.5 font-medium text-console-ink">
              {group.islandLabel}
            </td>
            <td className="px-3 py-1.5 font-mono-tabular text-console-ink-2">{formatKw(group.totalPlannedKw)}</td>
            <td className="px-3 py-1.5 font-mono-tabular text-console-ink-2">{formatKw(group.totalAppliedKw)}</td>
            <td className={`px-3 py-1.5 font-mono-tabular ${Math.abs(group.totalDeltaKw) > 1 ? "text-status-warn" : "text-console-ink-3"}`}>
              {formatSignedKw(group.totalDeltaKw)}
            </td>
          </tr>
          {group.rows.map((r) => (
            <tr key={r.assetId} className="border-b border-console-line/60">
              <td className="px-3 py-1.5 font-mono-tabular text-console-ink-2">{r.assetId}</td>
              <td className="px-3 py-1.5 font-mono-tabular text-console-ink-2">{r.cellId}</td>
              <td className="px-3 py-1.5 text-console-ink-2">{r.kind}</td>
              <td className="px-3 py-1.5 font-mono-tabular text-console-ink-2">{formatKw(r.plannedKw)}</td>
              <td className="px-3 py-1.5 font-mono-tabular text-console-ink-2">{formatKw(r.appliedKw)}</td>
              <td className={`px-3 py-1.5 font-mono-tabular ${Math.abs(r.deltaKw) > 1 ? "text-status-warn" : "text-console-ink-3"}`}>
                {formatSignedKw(r.deltaKw)}
              </td>
            </tr>
          ))}
        </tbody>
      ))}
    </table>
  );
}
