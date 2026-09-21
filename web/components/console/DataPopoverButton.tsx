"use client";

import { useState } from "react";
import { LiveToggle } from "./LiveToggle";
import type { DataButtonStatus } from "@/lib/console/dataStatus";

const TONE_CLASS: Record<DataButtonStatus["tone"], string> = {
  good: "border-status-good text-status-good",
  warn: "border-status-warn text-status-warn",
  default: "border-console-line-2 text-console-ink-2",
};

interface DataPopoverButtonProps {
  status: DataButtonStatus;
  showElering: boolean;
  eleringName: string;
  overlaySummaryLabel?: string | null;
  baseline: boolean;
  onToggleBaseline?: () => void;
}

/**
 * TopBar's single "Data" button (supervisor follow-up: the individual feed-age chips, Refresh,
 * baseline toggle and overlay-summary badge were, together with the city/scenario/controller
 * pickers, wide enough to wrap the bar onto 2-3 lines at 1440px -- see
 * `topbar-one-line.spec.ts`). The button's own label always carries the single worst status
 * (`dataButtonStatus`) so a mentor reads "something's stale" at a glance without opening anything;
 * the panel underneath is where the detail (which feed, Refresh, baseline, overlay summary) lives.
 */
export function DataPopoverButton({ status, showElering, eleringName, overlaySummaryLabel, baseline, onToggleBaseline }: DataPopoverButtonProps) {
  const [open, setOpen] = useState(false);

  return (
    <div className="relative">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-label="Data feed status"
        className={`inline-flex h-[24px] items-center gap-1.5 rounded-[var(--radius-sm)] border px-2 font-mono-tabular text-[11px] ${TONE_CLASS[status.tone]}`}
      >
        {status.text}
      </button>
      {open && (
        <div className="absolute right-0 top-[30px] z-20 flex w-[280px] flex-col gap-2 rounded-[var(--radius-md)] border border-console-line bg-console-panel p-3 shadow-lg">
          <div className="flex items-center justify-between">
            <span className="text-[10px] uppercase tracking-wide text-console-ink-3">Data feeds</span>
            <button type="button" onClick={() => setOpen(false)} aria-label="Close" className="text-[11px] text-console-ink-3 hover:text-console-ink">
              ✕
            </button>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <LiveToggle showElering={showElering} eleringName={eleringName} />
          </div>
          {onToggleBaseline && (
            <label className="flex items-center gap-1.5 text-[11px] text-console-ink-2">
              <input type="checkbox" checked={baseline} onChange={onToggleBaseline} className="h-3 w-3" />
              Baseline (no overlay)
            </label>
          )}
          {overlaySummaryLabel && <p className="text-[11px] text-console-ink-2">{overlaySummaryLabel}</p>}
        </div>
      )}
    </div>
  );
}
