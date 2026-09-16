interface CardProps extends React.HTMLAttributes<HTMLDivElement> {
  tone?: "default" | "warn" | "crit";
}

const TONE_CLASS: Record<NonNullable<CardProps["tone"]>, string> = {
  default: "border-[#e7e1d6] bg-white",
  warn: "border-[#f2cf9a] bg-[#fdf3e2]",
  crit: "border-[#f2b3ab] bg-[#fdecea]",
};

/** The resident app's rounded card surface — every board (persona chooser, everyday, crisis) uses
 * this same shape, just with a different border/fill for warning and emergency banners. */
export function Card({ tone = "default", className = "", ...props }: CardProps) {
  return <div className={`rounded-2xl border p-4 ${TONE_CLASS[tone]} ${className}`} {...props} />;
}
