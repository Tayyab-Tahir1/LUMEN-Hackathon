import { Panel } from "@/components/ui/Panel";
import type { CompareDeltaRow } from "@/lib/console/compareView";

const DELTA_CLASS: Record<CompareDeltaRow["improved"], string> = {
  better: "text-status-good",
  same: "text-console-ink-3",
  worse: "text-status-serious",
};

/** The two KPI columns side by side with the delta (S6 fix round item 9, PLAN §8 "replay compare"):
 * strict survival per tier and unserved essential energy, current practice vs Lumen. */
export function CompareDeltaTable({ rows }: { rows: CompareDeltaRow[] }) {
  if (rows.length === 0) return null;
  return (
    <Panel title="Lumen vs current practice" bodyClassName="p-3 text-[11.5px]">
      <table className="w-full border-collapse">
        <thead>
          <tr className="border-b border-console-line text-left text-[10px] text-console-ink-3 uppercase">
            <th className="py-1 font-medium">Metric</th>
            <th className="py-1 font-medium">Current practice</th>
            <th className="py-1 font-medium">Lumen</th>
            <th className="py-1 font-medium">Δ</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.label} className="border-b border-console-line/60">
              <td className="py-1 text-console-ink">{r.label}</td>
              <td className="py-1 font-mono-tabular text-console-ink-2">{r.baseline}</td>
              <td className="py-1 font-mono-tabular text-console-ink-2">{r.lumen}</td>
              <td className={`py-1 font-mono-tabular ${DELTA_CLASS[r.improved]}`}>{r.delta}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Panel>
  );
}
