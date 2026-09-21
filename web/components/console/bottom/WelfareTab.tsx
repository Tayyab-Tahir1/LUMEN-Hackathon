"use client";

import { useWelfareQuery } from "@/lib/api/citizenQueries";
import { Badge } from "@/components/ui/Badge";
import type { components } from "@/lib/api/types";

const KIND_LABEL: Record<string, string> = { ok: "OK", need_help: "Need help", outage: "Outage", volunteer_ev: "Volunteer EV" };

/** `CheckinResponse.priority` (docs/API.md "Vulnerable segment"): server-computed true iff the
 * check-in's profile has `medical_dependency: true`. */
function isPriorityCheckin(entry: components["schemas"]["CheckinResponse"]): boolean {
  return entry.priority === true;
}

/** "Welfare" tab, available in both normal and emergency bottom-tab sets (S7 fix round 2, item 1
 * -- check-ins don't wait for the risk state to reach Emergency): counts per cell plus the
 * need-help worklist from resident check-ins (`GET /runs/{id}/welfare`). */
export function WelfareTab({ runId }: { runId: string | null }) {
  const { data } = useWelfareQuery(runId);

  if (!runId) {
    return <p className="p-3 text-[11.5px] text-console-ink-3">No run selected.</p>;
  }
  if (!data || data.counts_by_cell.length === 0) {
    return <p className="p-3 text-[11.5px] text-console-ink-3">No resident check-ins yet.</p>;
  }

  return (
    <div className="flex min-h-0 flex-1 gap-3 p-3">
      <table className="w-1/2 border-collapse text-[11px]">
        <thead>
          <tr className="border-b border-console-line text-left text-[10px] uppercase text-console-ink-3">
            <th className="px-2 py-1.5 font-medium">Cell</th>
            <th className="px-2 py-1.5 font-medium">OK</th>
            <th className="px-2 py-1.5 font-medium">Need help</th>
            <th className="px-2 py-1.5 font-medium">Outage</th>
            <th className="px-2 py-1.5 font-medium">Volunteer EV</th>
          </tr>
        </thead>
        <tbody className="font-mono-tabular">
          {data.counts_by_cell.map((c) => (
            <tr key={c.cell_id} className="border-b border-console-line/60">
              <td className="px-2 py-1.5 text-console-ink">{c.cell_id}</td>
              <td className="px-2 py-1.5 text-status-good">{c.ok}</td>
              <td className="px-2 py-1.5 text-status-crit">{c.need_help}</td>
              <td className="px-2 py-1.5 text-status-warn">{c.outage}</td>
              <td className="px-2 py-1.5 text-console-ink-2">{c.volunteer_ev}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="w-1/2 overflow-auto">
        <p className="mb-1.5 text-[10px] uppercase tracking-wide text-console-ink-3">Need-help worklist</p>
        <ul className="flex flex-col gap-1.5">
          {data.need_help.length === 0 && <li className="text-[11px] text-console-ink-3">None reported.</li>}
          {data.need_help.map((entry) => (
            <li key={entry.checkin_id} className="flex items-center justify-between gap-2 border-b border-console-line/60 pb-1.5 text-[11px]">
              <span className="min-w-0 truncate text-console-ink" title={entry.note ?? undefined}>
                cell {entry.cell_id}
                {entry.note ? ` — ${entry.note}` : ""}
              </span>
              <span className="flex shrink-0 items-center gap-1.5">
                {isPriorityCheckin(entry) && <Badge label="Vulnerable" tone="warn" outline={false} />}
                <Badge label={KIND_LABEL[entry.kind] ?? entry.kind} tone="crit" outline={false} />
              </span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
