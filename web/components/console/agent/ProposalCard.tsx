"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/Button";
import { kpiDeltaRows, setpointRows, isPendingVeto, statusLabel, vetoSecondsRemaining, type ProposalCard as ProposalCardData } from "@/lib/console/proposalView";

interface ProposalCardProps {
  proposal: ProposalCardData;
  onApprove: (note?: string) => void;
  onReject: (note?: string) => void;
  pending: boolean;
  /** Non-null surfaces a failed decision POST (S6 fix round item 2) — the card stays put and shows
   * this instead of disappearing, so a live proposal is never silently lost to a network error. */
  error?: string | null;
}

/** Used only until `ProposalCard.veto_deadline` exists on the wire — see `vetoSecondsRemaining`'s
 * docstring. Once the field lands this length is never read. */
const DECORATIVE_VETO_COUNTDOWN_S = 45;

const AUTONOMY_NOTE: Record<string, string> = {
  L0: "Advisory only — the agent cannot act at this autonomy level.",
  L1: "Autonomy L1: nothing is applied until you approve. Approvals, edits and rejections are written to the audit log.",
  L3: "Autonomy L3: this playbook is pre-approved and already applied — reject to reverse it.",
};

/**
 * One agent proposal card per `docs/design/png/proposal-card.png`: title + status chip, why-now,
 * KPI tiles, changes-vs-plan, evidence, an autonomy note, approve/edit/reject. Rendered as a 480px
 * right-hand sheet inside the map panel (S6 fix round item 5) rather than a small floating box.
 */
export function ProposalCard({ proposal, onApprove, onReject, pending, error = null }: ProposalCardProps) {
  const [editing, setEditing] = useState(false);
  const [note, setNote] = useState("");
  const [decorativeSecondsLeft, setDecorativeSecondsLeft] = useState(DECORATIVE_VETO_COUNTDOWN_S);
  const [realSecondsLeft, setRealSecondsLeft] = useState(() => vetoSecondsRemaining(proposal));
  const pendingVeto = isPendingVeto(proposal);
  const secondsLeft = realSecondsLeft ?? decorativeSecondsLeft;

  useEffect(() => {
    if (!pendingVeto) return;
    const id = setInterval(() => {
      setDecorativeSecondsLeft((s) => Math.max(0, s - 1));
      setRealSecondsLeft(vetoSecondsRemaining(proposal));
    }, 1000);
    return () => clearInterval(id);
  }, [pendingVeto, proposal]);

  const kpiRows = kpiDeltaRows(proposal);
  const setpoints = setpointRows(proposal);
  const decided = proposal.status === "approved" || proposal.status === "rejected";

  return (
    <div
      className="flex w-[480px] flex-col gap-3 rounded-[var(--radius-md)] border border-console-line p-4 text-[11px] shadow-lg"
      style={{ background: "var(--drawer-bg)" }}
      data-testid="proposal-card"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 flex-col gap-0.5">
          <h3 className="truncate text-[13px] font-semibold text-console-ink">{proposal.title}</h3>
          <span className="text-[10px] text-console-ink-3">
            Lumen Agent · {proposal.autonomy} · tick {proposal.tick}
          </span>
        </div>
        <span
          className="shrink-0 whitespace-nowrap rounded-[var(--radius-sm)] px-1.5 py-0.5 text-[10px]"
          style={{ border: "1px solid var(--map-feeder-flow)", color: "var(--map-feeder-flow)" }}
        >
          {statusLabel(proposal)}
        </span>
      </div>

      <div className="flex flex-col gap-1.5">
        <span className="text-[10px] uppercase tracking-wide text-console-ink-3">Why now</span>
        <p className="text-console-ink-2">{proposal.why_now}</p>
      </div>

      {kpiRows.length > 0 && (
        <div className="grid grid-cols-3 gap-2">
          {kpiRows.map((r) => (
            <div key={r.label} className="flex flex-col gap-0.5 rounded-[var(--radius-sm)] border border-console-line-2 bg-console-panel p-2">
              <span className="text-[9.5px] uppercase tracking-wide text-console-ink-3">{r.label}</span>
              <span className="font-mono-tabular text-[12px] text-console-ink">{r.value}</span>
            </div>
          ))}
        </div>
      )}

      {setpoints.length > 0 && (
        <div className="flex flex-col gap-1">
          <span className="text-[10px] uppercase tracking-wide text-console-ink-3">Changes vs current plan</span>
          <ul className="flex flex-col gap-0.5 text-[10.5px] text-console-ink-2">
            {setpoints.map((s) => (
              <li key={s.label}>{s.value}</li>
            ))}
          </ul>
        </div>
      )}

      {proposal.evidence && proposal.evidence.length > 0 && (
        <div className="flex flex-col gap-1">
          <span className="text-[10px] uppercase tracking-wide text-console-ink-3">Evidence</span>
          <ul className="flex flex-col gap-0.5 text-[10.5px] text-console-ink-3">
            {proposal.evidence.map((e, i) => (
              <li key={i}>· {e}</li>
            ))}
          </ul>
        </div>
      )}

      {!decided && (
        <div className="rounded-[var(--radius-sm)] border border-console-line-2 px-2 py-1 text-console-ink-3">
          {pendingVeto
            ? `${secondsLeft > 0 ? `Acting on this playbook in ${secondsLeft}s unless rejected` : "No objection raised"} — L2 autonomy`
            : (AUTONOMY_NOTE[proposal.autonomy] ?? AUTONOMY_NOTE.L1)}
        </div>
      )}

      {error && <p className="rounded-[var(--radius-sm)] border border-status-serious px-2 py-1 text-status-serious">{error}</p>}

      {decided ? (
        <div className={`rounded-[var(--radius-sm)] px-2 py-1 text-center ${proposal.status === "approved" ? "text-status-good" : "text-status-serious"}`}>
          {proposal.status}
        </div>
      ) : editing ? (
        <div className="flex flex-col gap-2">
          <textarea
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="Edit note (sent with the decision)"
            className="h-14 resize-none rounded-[var(--radius-sm)] border border-console-line-2 bg-console-panel p-1.5 text-console-ink"
          />
          <div className="flex gap-2">
            <Button onClick={() => onApprove(note)} disabled={pending}>
              Approve with note
            </Button>
            <Button variant="ghost" onClick={() => setEditing(false)} disabled={pending}>
              Cancel
            </Button>
          </div>
        </div>
      ) : (
        <div className="flex items-center gap-2">
          <Button onClick={() => onApprove()} disabled={pending}>
            Approve
          </Button>
          <Button variant="default" onClick={() => setEditing(true)} disabled={pending}>
            Edit
          </Button>
          <Button variant="danger" onClick={() => onReject()} disabled={pending}>
            Reject
          </Button>
          {proposal.proposal_id && <span className="ml-auto font-mono-tabular text-[10px] text-console-ink-3">#{proposal.proposal_id}</span>}
        </div>
      )}
    </div>
  );
}
