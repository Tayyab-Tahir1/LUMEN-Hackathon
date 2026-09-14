"use client";

import { useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/Button";
import { useActionsQuery, useDecideActionMutation } from "@/lib/api/queries";
import { useOperatorLogStore } from "@/lib/store/operatorLogStore";

/** "Actions" bottom tab: readiness actions the risk engine proposed at the run's latest state, with
 * operator approve/reject (docs/briefs/S6-lumen-web.md item 3 / docs/API.md's `list_run_actions` +
 * `decide_run_action`). */
export function ActionsTab({ runId, tick }: { runId: string | null; tick: number }) {
  const { data: actions } = useActionsQuery(runId);
  const decide = useDecideActionMutation(runId);
  const queryClient = useQueryClient();
  const appendLog = useOperatorLogStore((s) => s.append);

  if (!actions || actions.length === 0) {
    return <p className="p-3 text-[11.5px] text-console-ink-3">No readiness actions proposed at the current risk state.</p>;
  }

  return (
    <table className="w-full border-collapse text-[11px]">
      <thead>
        <tr className="border-b border-console-line text-left text-[10px] text-console-ink-3 uppercase">
          <th className="px-3 py-1.5 font-medium">Action</th>
          <th className="px-3 py-1.5 font-medium">Target</th>
          <th className="px-3 py-1.5 font-medium">Autonomy</th>
          <th className="px-3 py-1.5 font-medium">Risk state</th>
          <th className="px-3 py-1.5 font-medium">Decision</th>
        </tr>
      </thead>
      <tbody>
        {actions.map((a) => (
          <tr key={a.action_id} className="border-b border-console-line/60">
            <td className="px-3 py-1.5 text-console-ink">{a.label}</td>
            <td className="px-3 py-1.5 font-mono-tabular text-console-ink-2">{a.target}</td>
            <td className="px-3 py-1.5 font-mono-tabular text-console-ink-2">{a.autonomy}</td>
            <td className="px-3 py-1.5 text-console-ink-2">{a.risk_state}</td>
            <td className="px-3 py-1.5">
              {a.decided ? (
                <span className="text-console-ink-3">decided</span>
              ) : (
                <div className="flex gap-1.5">
                  <Button
                    className="h-[22px] px-2 text-[10.5px]"
                    disabled={decide.isPending}
                    onClick={() => {
                      decide.mutate(
                        { action_id: a.action_id, decision: "approved", tick },
                        {
                          onSuccess: () => {
                            queryClient.invalidateQueries({ queryKey: ["actions", runId] });
                            appendLog({ runId: runId ?? "", tick, kind: "action_decision", detail: `Approved: ${a.label}` });
                          },
                        },
                      );
                    }}
                  >
                    Approve
                  </Button>
                  <Button
                    variant="danger"
                    className="h-[22px] px-2 text-[10.5px]"
                    disabled={decide.isPending}
                    onClick={() => {
                      decide.mutate(
                        { action_id: a.action_id, decision: "rejected", tick },
                        {
                          onSuccess: () => {
                            queryClient.invalidateQueries({ queryKey: ["actions", runId] });
                            appendLog({ runId: runId ?? "", tick, kind: "action_decision", detail: `Rejected: ${a.label}` });
                          },
                        },
                      );
                    }}
                  >
                    Reject
                  </Button>
                </div>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
