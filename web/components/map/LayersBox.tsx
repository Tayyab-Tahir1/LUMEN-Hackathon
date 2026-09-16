"use client";

import type { MapLayerToggles } from "@/lib/map/mapLayers";

const LABELS: Record<keyof MapLayerToggles, string> = {
  cells: "Cells",
  sites: "Sites",
  islands: "Islands",
  flows: "Flows",
  evAvailability: "EV availability",
  chargers: "Chargers",
  weather: "Weather",
  feeders: "Feeders",
  welfare: "Welfare",
};

interface LayersBoxProps {
  toggles: MapLayerToggles;
  onChange: (key: keyof MapLayerToggles, value: boolean) => void;
}

export function LayersBox({ toggles, onChange }: LayersBoxProps) {
  return (
    <div className="absolute left-3 top-3 z-10 w-[150px] rounded-[var(--radius-md)] border border-console-line bg-console-panel/95 p-2.5 text-[11.5px]">
      <div className="mb-1.5 text-[10px] tracking-wide text-console-ink-3 uppercase">Layers</div>
      <ul className="flex flex-col gap-1">
        {(Object.keys(LABELS) as (keyof MapLayerToggles)[]).map((key) => (
          <li key={key}>
            <label className="flex cursor-pointer items-center gap-2">
              <input
                type="checkbox"
                checked={toggles[key]}
                onChange={(e) => onChange(key, e.target.checked)}
                className="h-3.5 w-3.5 accent-[#8ad6ea]"
              />
              <span className="text-console-ink-2">{LABELS[key]}</span>
            </label>
          </li>
        ))}
      </ul>
    </div>
  );
}
