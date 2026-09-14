"use client";

import { useState } from "react";
import { Button } from "@/components/ui/Button";

interface DrawerActionsProps {
  cellId: string;
  energised: boolean;
  onShed: () => void;
  onRestore: () => void;
  pending: boolean;
  /** Non-null disables both buttons and shows this reason instead (e.g. degraded/SCADA-lost mode). */
  disabledReason?: string | null;
  /** Non-null surfaces a failed shed/restore call (S6 fix round item 1) — buttons stay enabled so the
   * operator can retry. */
  actionError?: string | null;
}

/**
 * Cell shed/restore, each behind a second confirmation (docs/design/README.md: "Open breaker" style
 * operations are operator-only and ask for a second confirmation before applying). Breaker (feeder
 * switching) operations themselves are out of scope for the agent per the S6 brief — this tab only
 * ever proposes the operator's own cell-level override, logged via `POST .../cells/{id}/shed|restore`
 * (docs/API.md: audit-trail only, does not re-simulate the run).
 */
export function DrawerActions({ cellId, energised, onShed, onRestore, pending, disabledReason = null, actionError = null }: DrawerActionsProps) {
  const [confirming, setConfirming] = useState<"shed" | "restore" | null>(null);

  const cancel = () => setConfirming(null);
  const commit = () => {
    if (confirming === "shed") onShed();
    if (confirming === "restore") onRestore();
    setConfirming(null);
  };

  if (confirming) {
    return (
      <div className="flex flex-col gap-3">
        <p className="text-console-ink">
          Confirm {confirming === "shed" ? "shedding" : "restoring"} cell <span className="font-mono-tabular">{cellId}</span>? This is
          logged to the audit trail and does not re-run the simulation.
        </p>
        <div className="flex gap-2">
          <Button variant="danger" onClick={commit} disabled={pending}>
            Confirm {confirming}
          </Button>
          <Button variant="ghost" onClick={cancel} disabled={pending}>
            Cancel
          </Button>
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-3">
      <p className="text-console-ink-3">Breaker operations are operator-only — the agent cannot open a breaker at any autonomy level.</p>
      {disabledReason && <p className="rounded-[var(--radius-sm)] border border-status-crit px-2 py-1 text-status-crit">{disabledReason}</p>}
      {actionError && <p className="rounded-[var(--radius-sm)] border border-status-serious px-2 py-1 text-status-serious">{actionError}</p>}
      <div className="flex gap-2">
        <Button variant="danger" onClick={() => setConfirming("shed")} disabled={!energised || Boolean(disabledReason)}>
          Shed cell
        </Button>
        <Button variant="default" onClick={() => setConfirming("restore")} disabled={energised || Boolean(disabledReason)}>
          Restore cell
        </Button>
      </div>
    </div>
  );
}
