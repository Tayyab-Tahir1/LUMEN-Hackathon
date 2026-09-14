"use client";

import { useActionsQuery } from "@/lib/api/queries";

/** Normal-mode "Readiness checklist" tab: the same readiness actions the emergency console's Actions
 * tab lets an operator approve/reject, framed here as a pre-event checklist rather than a decision
 * queue (day-to-day awareness, not an active incident) — reuses `list_run_actions` since readiness
 * actions are proposed off the risk state at any state, not only Emergency. */
export function ReadinessChecklistTab({ runId }: { runId: string | null }) {
  const { data: actions } = useActionsQuery(runId);
  if (!actions || actions.length === 0) {
    return <p className="p-3 text-[11.5px] text-console-ink-3">No readiness actions proposed at the current risk state.</p>;
  }
  return (
    <ul className="flex flex-col gap-1.5 p-3">
      {actions.map((a) => (
        <li key={a.action_id} className="flex items-center gap-2 text-[11px]">
          <span
            className={`flex h-4 w-4 shrink-0 items-center justify-center rounded-[3px] border text-[9px] ${
              a.decided ? "border-status-good text-status-good" : "border-console-line-2 text-transparent"
            }`}
          >
            ✓
          </span>
          <span className="text-console-ink">{a.label}</span>
          <span className="font-mono-tabular text-console-ink-3">{a.target}</span>
          <span className="ml-auto rounded-[var(--radius-sm)] border border-console-line-2 px-1.5 py-0.5 text-[10px] text-console-ink-3">{a.autonomy}</span>
        </li>
      ))}
    </ul>
  );
}
