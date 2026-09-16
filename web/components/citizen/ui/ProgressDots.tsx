interface ProgressDotsProps {
  step: number; // 0-indexed
  count: number;
}

/** Onboarding progress indicator (docs/briefs/S7-lumen-web.md addendum item 8: "progress dots"). */
export function ProgressDots({ step, count }: ProgressDotsProps) {
  return (
    <div className="flex items-center justify-center gap-2" role="progressbar" aria-valuenow={step + 1} aria-valuemin={1} aria-valuemax={count}>
      {Array.from({ length: count }, (_, i) => (
        <span
          key={i}
          className={`h-1.5 rounded-full transition-all ${i === step ? "w-6 bg-citizen-accent" : "w-1.5 bg-[#e7e1d6]"}`}
        />
      ))}
    </div>
  );
}
