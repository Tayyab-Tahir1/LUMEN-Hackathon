import type { components } from "@/lib/api/types";

export type ProposalCard = components["schemas"]["ProposalCard"];
export type AuditEntry = components["schemas"]["AuditEntry"];

export interface LabelledRow {
  label: string;
  value: string;
}

function formatKpiNumber(value: number): string {
  return Number.isFinite(value) ? value.toLocaleString("en-US", { maximumFractionDigits: 1 }) : "—";
}

/** `ProposalCard.kpi_deltas` is `{label, before, after, unit}[]` on the wire (`lumen_sim.agent.
 * proposals.KpiDelta`, landed S6 fix round item 10) — one labelled before→after tile per entry. */
export function kpiDeltaRows(card: ProposalCard): LabelledRow[] {
  return (card.kpi_deltas ?? []).map((d) => ({
    label: d.label,
    value: `${formatKpiNumber(d.before)} → ${formatKpiNumber(d.after)}${d.unit ? ` ${d.unit}` : ""}`,
  }));
}

/** `ProposalCard.setpoints` is `Record<string, unknown>[]` — shape varies per tool (a V2G dispatch
 * change has different keys than a draft_alert's `{segment, channel, language, text}` — see
 * `alertDraftsFromProposal` below for that one specifically). Renders every key generically here. */
export function setpointRows(card: ProposalCard): LabelledRow[] {
  return (card.setpoints ?? []).map((setpoint, i) => ({
    label: `#${i + 1}`,
    value: Object.entries(setpoint)
      .map(([k, v]) => `${k}=${typeof v === "number" ? v.toLocaleString("en-US") : String(v)}`)
      .join(" · "),
  }));
}

/** True for an L2 ("act within a pre-approved playbook") proposal, per `lumen_sim.agent.proposals.
 * initial_status`. A server-side scheduler now auto-applies a `pending_veto` card at its
 * `veto_deadline` unless rejected first (S6 fix round item 10 landed this) — see
 * `vetoSecondsRemaining` for the countdown itself. */
export function isPendingVeto(card: ProposalCard): boolean {
  return card.status === "pending_veto";
}

export function isPending(card: ProposalCard): boolean {
  return card.status === "pending_approval" || card.status === "pending_veto";
}

/** Seconds until `ProposalCard.veto_deadline` (ISO timestamp), or `null` if the card carries none
 * (e.g. not `pending_veto`). */
export function vetoSecondsRemaining(card: ProposalCard): number | null {
  if (!card.veto_deadline) return null;
  const ms = new Date(card.veto_deadline).getTime() - Date.now();
  return Number.isFinite(ms) ? Math.max(0, Math.round(ms / 1000)) : null;
}

const STATUS_LABEL: Record<string, string> = {
  pending_approval: "awaiting approval",
  pending_veto: "acting unless rejected",
  approved: "approved",
  rejected: "rejected",
};

export function statusLabel(card: ProposalCard): string {
  return STATUS_LABEL[card.status ?? ""] ?? String(card.status ?? "—");
}

/**
 * A `draft_alert` tool call packages its multilingual copy into `setpoints`, one entry per language:
 * `{segment, channel, language, text}` (`lumen_sim.agent.tools.draft_alert`). Extracts `{lang: text}`
 * for the Alerts publisher to prefill from — `null` if this proposal isn't a draft_alert result at all
 * (a stale/malformed setpoint just gets skipped rather than throwing).
 */
export function alertDraftsFromProposal(card: ProposalCard): Record<string, string> | null {
  if (card.tool_name !== "draft_alert") return null;
  const drafts: Record<string, string> = {};
  for (const setpoint of card.setpoints ?? []) {
    const language = setpoint.language;
    const text = setpoint.text;
    if (typeof language === "string" && typeof text === "string") drafts[language] = text;
  }
  return drafts;
}
