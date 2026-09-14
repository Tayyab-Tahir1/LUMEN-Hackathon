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
  telemetry?: React.ReactNode;
  powerFlow?: React.ReactNode;
  actions?: React.ReactNode;
  log?: React.ReactNode;
}

const TAB_CONTENT_KEY: Record<string, keyof InspectorDrawerProps> = {
  Overview: "overview",
  Telemetry: "telemetry",
  "Power flow": "powerFlow",
  Actions: "actions",
  Log: "log",
};

/**
 * One inspector drawer, 360px, inset 12px from the map panel's top/right edge (not full-height /
 * flush with the edge) — per map-expanded.png and S5 fix item 16: it must sit inside the map panel,
 * below the header, so it never covers the header's KPI chips. S6: cell, site and feeder selections
 * all route through this one shell (`components/console/Inspector.tsx` picks the content per kind);
 * a tab with no content slot supplied falls back to a "coming soon" placeholder.
 */
export function InspectorDrawer({ title, breadcrumb, badge, onClose, overview, telemetry, powerFlow, actions, log }: InspectorDrawerProps) {
  const [active, setActive] = useState(TABS[0]);
  const content: Partial<Record<string, React.ReactNode>> = { Overview: overview, Telemetry: telemetry, "Power flow": powerFlow, Actions: actions, Log: log };

  return (
    <div
      className="absolute right-3 top-3 z-10 flex max-h-[calc(100%-24px)] flex-col rounded-[var(--radius-md)] border border-console-line text-[11.5px] shadow-lg"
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
        {content[active] ?? <p className="text-console-ink-3">Coming in S7 — {TAB_CONTENT_KEY[active] ?? active}.</p>}
      </div>
    </div>
  );
}
