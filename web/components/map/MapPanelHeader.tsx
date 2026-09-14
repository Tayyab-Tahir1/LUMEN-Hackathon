import { formatKw, formatMw } from "@/lib/format";

interface MapPanelHeaderProps {
  expanded: boolean;
  cellCount: number;
  districtCount: number;
  population: number;
  summaryChip: string;
  essential: { servedKw: number; totalKw: number };
  islandCount: number;
  darkCellCount: number;
  fleet: { discharging: number; dischargingKw: number };
  gensets: { onCount: number; fuelMinHours: number | null };
  onToggleExpand: () => void;
}

/** MapPanel's header row — collapsed-view summary chip vs the expanded-view floating KPI chips
 * (docs/design/png/map-expanded.png). Split out of MapPanel.tsx to keep it under the 300-line budget. */
export function MapPanelHeader({
  expanded,
  cellCount,
  districtCount,
  population,
  summaryChip,
  essential,
  islandCount,
  darkCellCount,
  fleet,
  gensets,
  onToggleExpand,
}: MapPanelHeaderProps) {
  return (
    <header className="flex items-center gap-2 border-b border-console-line px-3 py-2">
      {expanded ? (
        <div className="flex flex-wrap items-center gap-2 text-[10.5px]">
          <span className="rounded-[var(--radius-sm)] border border-console-line-2 px-2 py-1 text-console-ink-2">
            Essential served {formatMw(essential.servedKw)} / {formatMw(essential.totalKw)}
          </span>
          <span className="rounded-[var(--radius-sm)] border border-console-line-2 px-2 py-1 text-console-ink-2">
            Islands {islandCount} · {darkCellCount} cells
          </span>
          <span className="rounded-[var(--radius-sm)] border border-console-line-2 px-2 py-1 text-console-ink-2">
            Discharging {fleet.discharging} EV · {formatKw(fleet.dischargingKw)}
          </span>
          <span className="rounded-[var(--radius-sm)] border border-console-line-2 px-2 py-1 text-console-ink-2">
            Gensets {gensets.onCount} on
            {gensets.fuelMinHours !== null ? ` · fuel min ${Math.round(gensets.fuelMinHours)} h` : ""}
          </span>
        </div>
      ) : (
        <h2 className="font-mono-tabular text-[11px] font-medium tracking-wide text-console-ink-2 uppercase">
          Resilience cells · {cellCount} cells · {districtCount} districts · pop {population.toLocaleString("en-US")}
        </h2>
      )}
      <input
        type="search"
        placeholder="find cell / site / feeder"
        aria-label="Find cell, site or feeder"
        className="ml-2 h-[24px] w-[220px] rounded-[var(--radius-sm)] border border-console-line-2 bg-console-panel-2 px-2 text-[11px] text-console-ink placeholder:text-console-ink-3"
      />
      {!expanded && (
        <span className="rounded-[var(--radius-sm)] border border-console-line-2 px-2 py-1 text-[10.5px] text-console-ink-2">{summaryChip}</span>
      )}
      <div className="flex-1" />
      <button
        type="button"
        onClick={onToggleExpand}
        aria-label={expanded ? "Collapse map" : "Expand map"}
        className="flex h-6 w-6 items-center justify-center rounded-[var(--radius-sm)] text-console-ink-2 hover:text-console-ink"
      >
        {expanded ? "⤡" : "⤢"}
      </button>
    </header>
  );
}
