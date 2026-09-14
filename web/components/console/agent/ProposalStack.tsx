"use client";

import { useState } from "react";
import { ProposalCard } from "./ProposalCard";
import { useAgentProposalsQuery, useDecideProposalMutation } from "@/lib/api/agentQueries";
import { isPending } from "@/lib/console/proposalView";

/** Floating stack of pending agent proposals, bottom-right of the map panel — the top-left (layers),
 * bottom-left (legend) and top-right (inspector drawer) corners are already spoken for. Shows the
 * newest pending proposal; older ones queue behind a "+N more" chip. Full history lives in the
 * "Agent audit" bottom tab either way, so nothing here is lost by only surfacing one at a time. */
export function ProposalStack({ runId }: { runId: string | null }) {
  const { data: proposals } = useAgentProposalsQuery(runId);
  const decide = useDecideProposalMutation(runId);
  const [dismissed, setDismissed] = useState<Set<string>>(new Set());
  const [decideError, setDecideError] = useState<string | null>(null);

  const pending = (proposals ?? []).filter((p) => isPending(p) && p.proposal_id && !dismissed.has(p.proposal_id));
  if (pending.length === 0) return null;
  const [top, ...rest] = pending;

  // A failed decision must not hide a still-pending proposal (S6 fix round item 2) — dismiss only
  // once the server has actually recorded the decision.
  const decideTop = (decision: "approved" | "rejected", note?: string) => {
    setDecideError(null);
    decide.mutate(
      { proposalId: top.proposal_id!, decision, note },
      {
        onSuccess: () => setDismissed((d) => new Set(d).add(top.proposal_id!)),
        onError: () => setDecideError("Could not submit the decision — the proposal is still pending. Try again."),
      },
    );
  };

  return (
    <div className="absolute bottom-3 right-3 z-10 flex flex-col items-end gap-1.5">
      {rest.length > 0 && (
        <span className="rounded-[var(--radius-sm)] border border-console-line-2 bg-console-panel/95 px-2 py-1 text-[10px] text-console-ink-3">
          +{rest.length} more proposal{rest.length === 1 ? "" : "s"}
        </span>
      )}
      <ProposalCard
        key={top.proposal_id}
        proposal={top}
        pending={decide.isPending}
        error={decideError}
        onApprove={(note) => decideTop("approved", note)}
        onReject={(note) => decideTop("rejected", note)}
      />
    </div>
  );
}
