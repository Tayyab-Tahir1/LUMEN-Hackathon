import type { IslandTableRow } from "@/lib/console/islandsAndEvents";
import { formatKw } from "@/lib/format";

/** Islands · from the current tick's `islands[]` — real S5 data, not a shell. See the S5 fix-round
 * report for which columns (anchor, grid-forming) are derived approximations vs. direct API fields. */
export function IslandsTable({ rows }: { rows: IslandTableRow[] }) {
  if (rows.length === 0) {
    return <p className="p-3 text-[11.5px] text-console-ink-3">No islands at the current tick.</p>;
  }
  return (
    <table className="w-full border-collapse text-[11px]">
      <thead>
        <tr className="border-b border-console-line text-left text-[10px] text-console-ink-3 uppercase">
          <th className="px-3 py-1.5 font-medium">Island</th>
          <th className="px-3 py-1.5 font-medium">Anchor</th>
          <th className="px-3 py-1.5 font-medium">Cells</th>
          <th className="px-3 py-1.5 font-medium">Grid-forming</th>
          <th className="px-3 py-1.5 font-medium">Served / essential</th>
          <th className="px-3 py-1.5 font-medium">Margin</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.id} className="border-b border-console-line/60">
            <td className="px-3 py-1.5 text-console-ink">{r.id}</td>
            <td className="px-3 py-1.5 font-mono-tabular text-console-ink-2">{r.anchor}</td>
            <td className="px-3 py-1.5 font-mono-tabular text-console-ink-2">{r.cellCount}</td>
            <td className="px-3 py-1.5 font-mono-tabular text-console-ink-2">{r.gridForming}</td>
            <td className="px-3 py-1.5 font-mono-tabular text-console-ink-2">
              {formatKw(r.servedKw)} / {formatKw(r.essentialKw)}
            </td>
            <td className={`px-3 py-1.5 font-mono-tabular ${r.marginKw < 0 ? "text-status-serious" : "text-status-good"}`}>
              {r.marginKw >= 0 ? "+" : ""}
              {formatKw(r.marginKw)}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
