"use client";

import { useState } from "react";
import { Tabs } from "@/components/ui/Tabs";

const TABS = ["Overview", "Telemetry", "Power flow", "Actions", "Log"];

interface InspectorDrawerProps {
  title: string;
  breadcrumb: string;
  badge?: string;
  onClose: () => void;
  overview: React.ReactNode;
}

/**
 * One inspector drawer, 360px, inset 12px from the map panel's top/right edge (not full-height /
 * flush with the edge) — per map-expanded.png and S5 fix item 16: it must sit inside the map panel,
 * below the header, so it never covers the header's KPI chips. Cells, sites and feeders in S5
 * (depot/vehicle drawers come in S7).
 */
export function InspectorDrawer({ title, breadcrumb, badge, onClose, overview }: InspectorDrawerProps) {
  const [active, setActive] = useState(TABS[0]);

  return (
    <div
      className="absolute right-3 top-3 flex max-h-[calc(100%-24px)] flex-col rounded-[var(--radius-md)] border border-console-line text-[11.5px] shadow-lg"
      style={{ width: "var(--drawer-width)", background: "var(--drawer-bg)" }}
    >
      <div className="flex items-center justify-between px-3 pt-2">
        <span className="truncate text-[10px] text-console-ink-3">{breadcrumb}</span>
        <button onClick={onClose} aria-label="Close inspector" className="text-console-ink-3 hover:text-console-ink">
          ×
        </button>
      </div>
      <div className="flex items-center gap-2 px-3 pb-2 pt-1">
        <h2 className="text-[13px] font-semibold text-console-ink">{title}</h2>
        {badge && (
          <span className="rounded-[var(--radius-sm)] border border-status-good px-1.5 py-0.5 text-[10px] text-status-good">
            {badge}
          </span>
        )}
      </div>
      <Tabs tabs={TABS} active={active} onChange={setActive} />
      <div className="flex-1 overflow-auto p-3">
        {active === "Overview" ? overview : <p className="text-console-ink-3">Coming in S6/S7 — {active}.</p>}
      </div>
    </div>
  );
}
