import { create } from "zustand";

/**
 * Client-side log of operator-issued actions (cell shed/restore, readiness-action decisions, alerts
 * published) for this browser session. `docs/API.md`'s "Known limitations" is explicit that these
 * POST endpoints are audit-trail-only with no read-back endpoint — this store is what the drawer's Log
 * tab and the bottom-tab Agent audit/Actions views show instead of fabricating a server-side history.
 */
export interface OperatorLogEntry {
  id: string;
  runId: string;
  cellId?: string;
  tick: number;
  kind: "cell_shed" | "cell_restore" | "action_decision" | "alert_published";
  detail: string;
  at: string; // ISO timestamp
}

interface OperatorLogState {
  entries: OperatorLogEntry[];
  append: (entry: Omit<OperatorLogEntry, "id" | "at">) => void;
}

let nextId = 0;

export const useOperatorLogStore = create<OperatorLogState>((set) => ({
  entries: [],
  append: (entry) =>
    set((state) => ({
      entries: [...state.entries, { ...entry, id: `log-${++nextId}`, at: new Date().toISOString() }],
    })),
}));

export function entriesForRun(entries: OperatorLogEntry[], runId: string | null): OperatorLogEntry[] {
  return runId ? entries.filter((e) => e.runId === runId) : [];
}

export function entriesForCell(entries: OperatorLogEntry[], runId: string | null, cellId: string): OperatorLogEntry[] {
  return entriesForRun(entries, runId).filter((e) => e.cellId === cellId);
}
