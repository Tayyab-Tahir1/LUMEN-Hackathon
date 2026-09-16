interface BigButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "danger" | "outline";
  icon?: React.ReactNode;
}

const VARIANT_CLASS: Record<NonNullable<BigButtonProps["variant"]>, string> = {
  primary: "bg-citizen-accent text-white border-citizen-accent",
  danger: "bg-citizen-accent-2 text-white border-citizen-accent-2",
  outline: "bg-white text-citizen-ink border-[#e7e1d6]",
};

/** One-thumb action button (44px+ touch target per UX guidelines) — used for the everyday tips
 * and the crisis mode two-way actions (I'm okay / I need help / report outage / volunteer EV). */
export function BigButton({ variant = "outline", icon, className = "", children, ...props }: BigButtonProps) {
  return (
    <button
      className={`flex h-14 flex-1 items-center justify-center gap-2 rounded-2xl border text-[15px] font-semibold transition-opacity active:opacity-80 disabled:opacity-40 ${VARIANT_CLASS[variant]} ${className}`}
      {...props}
    >
      {icon}
      {children}
    </button>
  );
}
