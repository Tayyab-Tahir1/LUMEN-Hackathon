import type { RiskState } from "@/lib/colors";

const RISK_PILL: Record<RiskState, { label: string; dot: string; text: string; border: string; bg: string }> = {
  normal: { label: "City normal", dot: "#2fa84f", text: "#1c6b34", border: "#bfe3c9", bg: "#eef8f0" },
  watch: { label: "City watch", dot: "#c98a06", text: "#8a5f04", border: "#f0dba3", bg: "#fbf3df" },
  warning: { label: "City warning", dot: "#c9622a", text: "#8a4419", border: "#f0c3a8", bg: "#fbeee4" },
  readiness: { label: "City readiness", dot: "#c9622a", text: "#8a4419", border: "#f0c3a8", bg: "#fbeee4" },
  emergency: { label: "Emergency", dot: "#e0474a", text: "#a5292c", border: "#f2b3ab", bg: "#fdecea" },
  restoration: { label: "City restoring", dot: "#2fa84f", text: "#1c6b34", border: "#bfe3c9", bg: "#eef8f0" },
};

interface StatusPillProps {
  state: RiskState;
  label?: string;
}

/** The city-state pill in the resident app's header (citizen-everyday.png / citizen-crisis.png) —
 * always dot + label, never colour alone, matching the reserved status-colour rule. */
export function StatusPill({ state, label }: StatusPillProps) {
  const style = RISK_PILL[state];
  return (
    <span
      className="inline-flex h-8 items-center gap-2 rounded-full border px-3 text-[13px] font-medium"
      style={{ borderColor: style.border, background: style.bg, color: style.text }}
    >
      <span className="h-2 w-2 rounded-full" style={{ background: style.dot }} aria-hidden />
      {label ?? style.label}
    </span>
  );
}
