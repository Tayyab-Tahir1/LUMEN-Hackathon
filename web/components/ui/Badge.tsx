interface BadgeProps {
  label: string;
  tone?: "default" | "good" | "warn" | "serious" | "crit" | "accent";
  icon?: React.ReactNode;
  outline?: boolean;
}

const TONE_STYLE: Record<NonNullable<BadgeProps["tone"]>, string> = {
  default: "border-console-line-2 text-console-ink-2",
  good: "border-status-good text-status-good",
  warn: "border-status-warn text-status-warn",
  serious: "border-status-serious text-status-serious",
  crit: "border-status-crit text-status-crit",
  accent: "text-console-ink",
};

/** Status/tier chip — 24px high per docs/design/README.md; always icon + label for status tones. */
export function Badge({ label, tone = "default", icon, outline = true }: BadgeProps) {
  return (
    <span
      className={`inline-flex h-[24px] items-center gap-1.5 rounded-[var(--radius-sm)] px-2 font-mono-tabular text-[11px] ${outline ? "border" : ""} ${TONE_STYLE[tone]}`}
      style={tone === "accent" ? { borderColor: "var(--map-feeder-flow)" } : undefined}
    >
      {icon}
      {label}
    </span>
  );
}
