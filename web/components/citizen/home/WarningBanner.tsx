import { Card } from "../ui/Card";

/** Storm/precursor warning card (citizen-everyday.png). Static demo copy -- wiring a specific
 * precursor signal into this card needs a per-signal narrative the risk engine doesn't expose
 * today (`sim/lumen_sim/risk/signals.py` gives thresholds/severities, not resident-facing text);
 * flagged rather than faked, matching this project's documented-gap convention. */
export function WarningBanner({ text }: { text: string }) {
  return (
    <Card tone="warn" className="flex items-start gap-3">
      <svg width={20} height={20} viewBox="0 0 24 24" className="mt-0.5 shrink-0 text-citizen-accent-2" aria-hidden>
        <path d="M4 19h16L12 4 4 19Zm8-3v-1m0-2v-4" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      <p className="text-[13.5px] leading-snug text-citizen-ink/80">{text}</p>
    </Card>
  );
}
