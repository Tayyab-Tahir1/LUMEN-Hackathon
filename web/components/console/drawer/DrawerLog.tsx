import type { OperatorLogEntry } from "@/lib/store/operatorLogStore";

const KIND_LABEL: Record<OperatorLogEntry["kind"], string> = {
  cell_shed: "Cell shed",
  cell_restore: "Cell restored",
  action_decision: "Readiness action",
  alert_published: "Alert published",
};

/** Log drawer tab: operator actions touching this object, this session (see operatorLogStore's
 * docstring for why this is client-tracked rather than read back from the API). */
export function DrawerLog({ entries }: { entries: OperatorLogEntry[] }) {
  if (entries.length === 0) {
    return <p className="text-console-ink-3">No operator actions on this object yet this session.</p>;
  }
  return (
    <ul className="flex flex-col gap-2">
      {[...entries].reverse().map((e) => (
        <li key={e.id} className="border-b border-console-line/60 pb-2">
          <div className="flex items-baseline justify-between">
            <span className="text-console-ink">{KIND_LABEL[e.kind]}</span>
            <span className="font-mono-tabular text-[10px] text-console-ink-3">tick {e.tick}</span>
          </div>
          <p className="text-console-ink-2">{e.detail}</p>
        </li>
      ))}
    </ul>
  );
}
