interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "default" | "danger" | "ghost";
}

const VARIANT_CLASS: Record<NonNullable<ButtonProps["variant"]>, string> = {
  default: "border-console-line-2 bg-console-panel-2 text-console-ink hover:border-console-ink-3",
  danger: "border-status-crit text-status-crit hover:bg-status-crit/10",
  ghost: "border-transparent text-console-ink-2 hover:text-console-ink",
};

/** Danger buttons (e.g. "Open breaker") must be confirmed a second time by the caller — see docs/design/README.md. */
export function Button({ variant = "default", className = "", ...props }: ButtonProps) {
  return (
    <button
      className={`h-[28px] rounded-[var(--radius-sm)] border px-3 text-[11.5px] font-medium transition-colors disabled:opacity-40 ${VARIANT_CLASS[variant]} ${className}`}
      {...props}
    />
  );
}
