"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import MaplibreMap, { useControl } from "react-map-gl/maplibre";
import type { MapEvent } from "react-map-gl/maplibre";
import { MapboxOverlay } from "@deck.gl/mapbox";
import type { PickingInfo } from "@deck.gl/core";
import type { Map as MaplibreMapInstance } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { useCityQuery } from "@/lib/api/queries";
import { initialBasemapStyle, isOfflineMode, TALLINN_CENTER, TALLINN_ZOOM } from "@/lib/map/basemap";
import { useVerifiedVectorUpgrade } from "@/lib/map/useVerifiedVectorUpgrade";
import {
  buildCellsLayer,
  buildDistrictsLayer,
  buildSitesLayer,
  buildFeederFlowsLayer,
  buildFixedMarkersLayers,
  buildCellFeatures,
  buildDistrictFeatures,
  DEFAULT_TOGGLES_EMERGENCY,
  DEFAULT_TOGGLES_NORMAL,
  type MapLayerToggles,
  type MapMode,
} from "@/lib/map/mapLayers";
import { hoverContentFor, type HoverCardContent } from "@/lib/map/hoverContent";
import { cellStateSelector, essentialServedSelector, gensetFleetSelector, fleetStripSelector } from "@/lib/store/selectors";
import type { TickRecord } from "@/lib/store/ringBuffer";
import { formatKw, formatMw } from "@/lib/format";
import { LayersBox } from "./LayersBox";
import { MapLegend } from "./MapLegend";
import { MapHoverCard } from "./MapHoverCard";

function DeckOverlay({ layers, onHover }: { layers: unknown[]; onHover: (info: PickingInfo) => void }) {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const overlay = useControl<MapboxOverlay>(() => new MapboxOverlay({ interleaved: false, layers: layers as any[], onHover }));
  useEffect(() => {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    overlay.setProps({ layers: layers as any[], onHover });
  }, [overlay, layers, onHover]);
  return null;
}

const HOVER_DELAY_MS = 150;

interface MapPanelProps {
  cityId: string;
  mode: MapMode;
  tick: TickRecord | undefined;
  expanded: boolean;
  onToggleExpand: () => void;
  onSelectCell: (cellId: string | null) => void;
  selectedCellId: string | null;
  /** Rendered inside the map panel, below the header (top 12px / right 12px, per map-expanded.png) —
   * so it shares the same fullscreen stacking context as the map when `expanded`, per S5 fix item 7/16. */
  inspector?: React.ReactNode;
}

export function MapPanel({
  cityId,
  mode,
  tick,
  expanded,
  onToggleExpand,
  onSelectCell,
  selectedCellId,
  inspector,
}: MapPanelProps) {
  const { data: city } = useCityQuery(cityId);
  const [toggles, setToggles] = useState<MapLayerToggles>(() =>
    mode === "emergency" ? DEFAULT_TOGGLES_EMERGENCY : DEFAULT_TOGGLES_NORMAL,
  );
  const [togglesMode, setTogglesMode] = useState<MapMode>(mode);
  const [mapInstance, setMapInstance] = useState<MaplibreMapInstance | null>(null);
  const [mapIdle, setMapIdle] = useState(false);

  // Exposed as `data-map-idle` for tooling (screenshot.mjs) to wait on instead of a blind sleep.
  useEffect(() => {
    if (!mapInstance) return;
    const onIdle = () => setMapIdle(true);
    mapInstance.once("idle", onIdle);
    return () => {
      mapInstance.off("idle", onIdle);
    };
  }, [mapInstance]);

  // Reset layer toggles to the mode's defaults when the mode itself changes (not on every render) —
  // a render-phase state adjustment rather than an effect, per React's "adjusting state on prop change" guidance.
  if (mode !== togglesMode) {
    setTogglesMode(mode);
    setToggles(mode === "emergency" ? DEFAULT_TOGGLES_EMERGENCY : DEFAULT_TOGGLES_NORMAL);
  }

  // Starts on the always-working Esri raster; upgrades to the OpenFreeMap vector style only once a
  // real tile-loaded event confirms it, reverting on a 6s watchdog or a map error. See S5 fix item 1.
  useVerifiedVectorUpgrade(mapInstance, !isOfflineMode());

  // Geometry -> GeoJSON conversion depends only on `city`, never on tick/mode/toggles/selection —
  // memoised separately so picking a cell or advancing playback doesn't rebuild every feature. (S5 fix hygiene.)
  const cellFeatures = useMemo(() => buildCellFeatures(city?.cells ?? []), [city]);
  const districtFeatures = useMemo(() => buildDistrictFeatures(city?.districts ?? []), [city]);
  const cellsById = useMemo(() => new Map((city?.cells ?? []).map((c) => [c.id, c])), [city]);
  const sitesById = useMemo(() => new Map((city?.sites ?? []).map((s) => [s.id, s])), [city]);
  const popMax = useMemo(() => Math.max(1, ...(city?.cells ?? []).map((c) => c.population_estimate)), [city]);

  const cellState = useMemo(() => cellStateSelector(tick), [tick]);
  const islands = useMemo(() => tick?.islands ?? [], [tick]);

  const layers = useMemo(() => {
    if (!city) return [];
    const out: unknown[] = [];
    out.push(buildDistrictsLayer(districtFeatures));
    if (toggles.cells) {
      out.push(buildCellsLayer(cellFeatures, cellsById, cellState, mode, popMax, selectedCellId, onSelectCell));
    }
    if (toggles.flows && tick) {
      out.push(...buildFeederFlowsLayer(city.edges, cellsById, islands, tick));
    }
    if (toggles.sites) {
      out.push(...buildSitesLayer(city.sites, expanded));
    }
    out.push(...buildFixedMarkersLayers(mode, expanded));
    return out;
  }, [city, cellFeatures, districtFeatures, cellsById, toggles, cellState, mode, popMax, selectedCellId, islands, onSelectCell, tick, expanded]);

  const [hover, setHover] = useState<{ x: number; y: number; content: HoverCardContent } | null>(null);
  const hoverTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const handleHover = useCallback(
    (info: PickingInfo) => {
      if (hoverTimerRef.current) {
        clearTimeout(hoverTimerRef.current);
        hoverTimerRef.current = null;
      }
      if (!info.object || !info.layer) {
        setHover(null);
        return;
      }
      const content = hoverContentFor(info.layer.id, info.object, { cellsById, sitesById, tick, cellState });
      if (!content) {
        setHover(null);
        return;
      }
      const x = info.x;
      const y = info.y;
      hoverTimerRef.current = setTimeout(() => setHover({ x, y, content }), HOVER_DELAY_MS);
    },
    [cellsById, sitesById, tick, cellState],
  );
  useEffect(() => () => {
    if (hoverTimerRef.current) clearTimeout(hoverTimerRef.current);
  }, []);

  const districtCount = city?.districts.length ?? 0;
  const cellCount = city?.cells.length ?? 0;
  const population = city?.cells.reduce((s, c) => s + c.population_estimate, 0) ?? 0;
  const forcedOffCount = tick?.forced_off_cell_ids.length ?? 0;
  const summaryChip =
    mode === "emergency"
      ? `${islands.length} island${islands.length === 1 ? "" : "s"}${forcedOffCount ? ` · ${forcedOffCount} cells rotation-on` : ""}`
      : "all cells energised · 21.4 MW V2G flexibility";

  const essential = useMemo(() => essentialServedSelector(tick), [tick]);
  const gensets = useMemo(() => gensetFleetSelector(tick), [tick]);
  const fleet = useMemo(() => fleetStripSelector(tick), [tick]);
  const darkCellCount = new Set(islands.flatMap((i) => i.dark_cell_ids)).size;

  return (
    <div
      className={`flex h-full w-full flex-col rounded-[var(--radius-md)] border border-console-line bg-console-panel ${expanded ? "fixed inset-0 z-50" : ""}`}
      data-testid="map-panel"
      data-cell-count={cellCount}
      data-map-idle={mapIdle}
    >
      <header className="flex items-center gap-2 border-b border-console-line px-3 py-2">
        {expanded ? (
          <div className="flex flex-wrap items-center gap-2 text-[10.5px]">
            <span className="rounded-[var(--radius-sm)] border border-console-line-2 px-2 py-1 text-console-ink-2">
              Essential served {formatMw(essential.servedKw)} / {formatMw(essential.totalKw)}
            </span>
            <span className="rounded-[var(--radius-sm)] border border-console-line-2 px-2 py-1 text-console-ink-2">
              Islands {islands.length} · {darkCellCount} cells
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
          <span className="rounded-[var(--radius-sm)] border border-console-line-2 px-2 py-1 text-[10.5px] text-console-ink-2">
            {summaryChip}
          </span>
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
      <div className="relative min-h-0 flex-1">
        <MaplibreMap
          onLoad={(e: MapEvent) => setMapInstance(e.target)}
          mapStyle={initialBasemapStyle()}
          initialViewState={{ longitude: TALLINN_CENTER[0], latitude: TALLINN_CENTER[1], zoom: TALLINN_ZOOM }}
          style={{ width: "100%", height: "100%" }}
          attributionControl={false}
        >
          <DeckOverlay layers={layers} onHover={handleHover} />
        </MaplibreMap>
        <LayersBox toggles={toggles} onChange={(key, value) => setToggles((t) => ({ ...t, [key]: value }))} />
        <MapLegend mode={mode} expanded={expanded} />
        {inspector}
        {hover && <MapHoverCard x={hover.x} y={hover.y} content={hover.content} />}
        <span className="absolute bottom-1 right-2 text-[8.5px] text-console-ink-3">
          © Esri, HERE, Garmin, OpenStreetMap contributors
        </span>
      </div>
    </div>
  );
}
