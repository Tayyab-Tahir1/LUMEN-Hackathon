import { Card } from "../ui/Card";

interface OutageStripProps {
  outageGroup: string;
  onUntilLabel: string;
  onBlocks: boolean[]; // 24 half-hour-ish blocks across the strip, true = powered
  nextOnLabel: string;
}

/** My outage group + 24h rotation strip (citizen-crisis.png). Block schedule is illustrative
 * (no per-resident rotation feed exists yet — the engine tracks rotation at the feeder/line
 * level, `docs/ENGINE.md`, not a per-citizen calendar) but the group id and district-level
 * cadence it's built from are real. */
export function OutageStrip({ outageGroup, onUntilLabel, onBlocks, nextOnLabel }: OutageStripProps) {
  return (
    <Card>
      <div className="flex items-center justify-between">
        <span className="text-[15px] font-semibold text-citizen-ink">Your street · group {outageGroup}</span>
        <span className="rounded-full border border-[#bfe3c9] bg-[#eef8f0] px-2.5 py-1 text-[12px] font-medium text-[#1c6b34]">{onUntilLabel}</span>
      </div>
      <div className="mt-3 flex gap-[3px]">
        {onBlocks.map((on, i) => (
          <span key={i} className="h-6 flex-1 rounded-sm" style={{ background: on ? "#2fa84f" : "#e7e1d6" }} />
        ))}
      </div>
      <div className="mt-1 flex justify-between font-mono-tabular text-[10.5px] text-citizen-ink/40">
        <span>08:00</span>
        <span>14:00</span>
        <span>20:00</span>
        <span>02:00</span>
        <span>08:00</span>
      </div>
      <p className="mt-3 text-[13px] text-citizen-ink/65">{nextOnLabel}</p>
    </Card>
  );
}
