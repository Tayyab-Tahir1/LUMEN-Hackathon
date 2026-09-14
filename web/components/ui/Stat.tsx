interface StatProps {
  label: string;
  value: string;
  sub?: string;
  tone?: "default" | "good" | "warn" | "serious" | "crit";
  /** Shown as a native tooltip on the value — use for "not exposed by API yet" on a "—" value. */
  title?: string;
}

const TONE_CLASS: Record<NonNullable<StatProps["tone"]>, string> = {
  default: "text-console-ink",
  good: "text-status-good",
  warn: "text-status-warn",
  serious: "text-status-serious",
  crit: "text-status-crit",
};

export function Stat({ label, value, sub, tone = "default", title }: StatProps) {
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <span className="text-[10px] tracking-wide text-console-ink-3 uppercase truncate">{label}</span>
      <span
        className={`font-mono-tabular text-xl leading-none font-medium ${TONE_CLASS[tone]} ${title ? "cursor-help" : ""}`}
        title={title}
      >
        {value}
      </span>
      {sub && (
        <span className="text-[10.5px] text-console-ink-3 truncate" title={title}>
          {sub}
        </span>
      )}
    </div>
  );
}
