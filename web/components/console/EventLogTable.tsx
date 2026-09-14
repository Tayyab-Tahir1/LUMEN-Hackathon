import type { EventLogRow } from "@/lib/console/islandsAndEvents";

/** Event log · from `risk.state` transitions across the buffered ticks — real S5 data, not a shell. */
export function EventLogTable({ rows }: { rows: EventLogRow[] }) {
  if (rows.length === 0) {
    return <p className="p-3 text-[11.5px] text-console-ink-3">No risk-state transitions in the buffered ticks yet.</p>;
  }
  return (
    <table className="w-full border-collapse text-[11px]">
      <thead>
        <tr className="border-b border-console-line text-left text-[10px] text-console-ink-3 uppercase">
          <th className="px-3 py-1.5 font-medium">Time</th>
          <th className="px-3 py-1.5 font-medium">Tick</th>
          <th className="px-3 py-1.5 font-medium">Transition</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.tick} className="border-b border-console-line/60">
            <td className="px-3 py-1.5 font-mono-tabular text-console-ink-2">{r.time}</td>
            <td className="px-3 py-1.5 font-mono-tabular text-console-ink-2">{r.tick}</td>
            <td className="px-3 py-1.5 text-console-ink">{r.transition}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
