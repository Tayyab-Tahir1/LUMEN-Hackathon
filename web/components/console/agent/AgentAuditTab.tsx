"use client";

import { useAgentAuditQuery } from "@/lib/api/agentQueries";

const KIND_LABEL: Record<string, string> = {
  llm_response: "LLM response",
  tool_call: "Tool call",
  tool_refused: "Tool refused",
  proposal_created: "Proposal created",
  proposal_approved: "Proposal approved",
  proposal_rejected: "Proposal rejected",
  budget_fallback: "Budget fallback",
};

/** "Agent audit" bottom tab (both emergency and normal modes per the S6 brief): the agent runtime's
 * own audit trail (`GET /runs/{id}/agent/audit` — `lumen_sim.agent.audit.AuditEntry`), covering every
 * LLM turn, tool call and proposal decision, with token/cost accounting per entry. */
export function AgentAuditTab({ runId }: { runId: string | null }) {
  const { data: entries } = useAgentAuditQuery(runId);

  if (!entries || entries.length === 0) {
    return <p className="p-3 text-[11.5px] text-console-ink-3">No agent activity logged yet this run.</p>;
  }

  return (
    <table className="w-full border-collapse text-[11px]">
      <thead>
        <tr className="border-b border-console-line text-left text-[10px] text-console-ink-3 uppercase">
          <th className="px-3 py-1.5 font-medium">Time</th>
          <th className="px-3 py-1.5 font-medium">Kind</th>
          <th className="px-3 py-1.5 font-medium">Tool</th>
          <th className="px-3 py-1.5 font-medium">Detail</th>
          <th className="px-3 py-1.5 font-medium">Tokens</th>
          <th className="px-3 py-1.5 font-medium">Cost</th>
        </tr>
      </thead>
      <tbody>
        {[...entries].reverse().map((e, i) => (
          <tr key={e.entry_id ?? i} className="border-b border-console-line/60">
            <td className="px-3 py-1.5 font-mono-tabular text-console-ink-3">{e.at ? new Date(e.at).toISOString().slice(11, 19) : "—"}</td>
            <td className="px-3 py-1.5 text-console-ink">{KIND_LABEL[e.kind] ?? e.kind}</td>
            <td className="px-3 py-1.5 font-mono-tabular text-console-ink-2">{e.tool_name ?? "—"}</td>
            <td className="px-3 py-1.5 text-console-ink-2">{e.detail || "—"}</td>
            <td className="px-3 py-1.5 font-mono-tabular text-console-ink-3">
              {e.input_tokens || e.output_tokens ? `${e.input_tokens}→${e.output_tokens}` : "—"}
            </td>
            <td className="px-3 py-1.5 font-mono-tabular text-console-ink-3">{e.cost_usd ? `$${e.cost_usd.toFixed(4)}` : "—"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
