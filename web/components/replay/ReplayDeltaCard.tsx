"use client";

import { Button } from "@/components/ui/Button";
import type { DeltaCardText } from "@/lib/replay/replayView";
import { exportDeltaCardPng } from "@/lib/replay/exportDeltaCardPng";

interface ReplayDeltaCardProps {
  eventName: string;
  text: DeltaCardText;
}

/**
 * Headline delta card, second-round layout (supervisor correction: survival hours is a step
 * function on a materiality threshold, e.g. `storm_multiday`'s T0-D figure jumping 5.75h -> 84h
 * from a re-tiering that barely moved the physical shortfall, so it can't be the lead number).
 * Line 1 is the one hero metric (essential MWh served, smooth/monotonic); everything else --
 * survival, the comfort trade, avoided essential value, sheltered -- is supporting detail below it.
 * PNG export mirrors this exact hierarchy. */
export function ReplayDeltaCard({ eventName, text }: ReplayDeltaCardProps) {
  return (
    <div className="flex flex-col gap-2 rounded-[var(--radius-md)] border border-console-line bg-console-panel p-4">
      <div className="flex items-center justify-between">
        <span className="text-[10px] uppercase tracking-wide text-console-ink-3">{eventName} · Lumen vs current practice</span>
        <Button variant="ghost" onClick={() => exportDeltaCardPng(eventName, text)}>
          Export PNG
        </Button>
      </div>
      <span
        className={`font-mono-tabular text-[20px] font-semibold ${text.essentialServed.isNegative ? "text-status-crit" : "text-status-good"}`}
      >
        {text.essentialServed.text}
      </span>
      <div className="flex flex-col gap-1 font-mono-tabular text-[12px]">
        <span className="text-console-ink-2">{text.survival}</span>
        {text.comfortUnserved != null && <span className="text-console-ink-3">{text.comfortUnserved}</span>}
        <span className={text.avoidedEssentialValue.isNegative ? "text-status-crit" : "text-status-good"}>
          {text.avoidedEssentialValue.text}
        </span>
        {text.sheltered != null && <span style={{ color: "#8ad6ea" }}>{text.sheltered}</span>}
      </div>
    </div>
  );
}
