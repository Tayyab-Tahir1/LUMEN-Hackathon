"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import MaplibreMap, { useControl } from "react-map-gl/maplibre";
import type { MapEvent } from "react-map-gl/maplibre";
import { MapboxOverlay } from "@deck.gl/mapbox";
import type { PickingInfo } from "@deck.gl/core";
import type { Map as MaplibreMapInstance } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { useCityQuery, useWeatherQuery } from "@/lib/api/queries";
import { useWelfareQuery } from "@/lib/api/citizenQueries";
import { initialBasemapStyle, isOfflineMode, TALLINN_CENTER, TALLINN_ZOOM } from "@/lib/map/basemap";
import { useVerifiedVectorUpgrade } from "@/lib/map/useVerifiedVectorUpgrade";
import {
  buildCellsLayer,
  buildDistrictsLayer,
  buildSitesLayer,
  buildFeederFlowsLayer,
  buildFixedMarkersLayers,
  buildWeatherRasterLayer,
  buildWelfareLayer,
  buildCellFeatures,
  buildDistrictFeatures,
  DEFAULT_TOGGLES_EMERGENCY,
  DEFAULT_TOGGLES_NORMAL,
  type MapLayerToggles,
  type MapMode,
} from "@/lib/map/mapLayers";
import { hoverContentFor, type HoverCardContent } from "@/lib/map/hoverContent";
import { useMapSelectionClicks } from "@/lib/map/useMapSelectionClicks";
import { cellStateSelector, essentialServedSelector, gensetFleetSelector, fleetStripSelector } from "@/lib/store/selectors";
import type { TickRecord } from "@/lib/store/ringBuffer";
import { asBboxTuple } from "@/lib/api/guards";
import type { Selection } from "@/lib/console/selection";
import { LayersBox } from "./LayersBox";
import { MapLegend } from "./MapLegend";
import { MapHoverCard } from "./MapHoverCard";
import { MapPanelHeader } from "./MapPanelHeader";
import { ProposalStack } from "@/components/console/agent/ProposalStack";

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
  onSelect: (selection: Selection | null) => void;
  selection: Selection | null;
  /** Rendered inside the map panel, below the header (top 12px / right 12px, per map-expanded.png) —
   * so it shares the same fullscreen stacking context as the map when `expanded`, per S5 fix item 7/16. */
  inspector?: React.ReactNode;
  /** Drives the bottom-right agent proposal stack — `null` while no run is selected. */
  runId: string | null;
  /** Hour index (0-71) into the 72 h weather forecast, shared with the normal-mode Weather bottom
   * tab's scrubber so both read the same hour. */
  weatherHourIndex: number;
  /** SCADA-lost mode — desaturates the basemap and shows a "MANUAL MODE" badge (docs/briefs/
   * S6-lumen-web.md item 5: "switch the map to the manual-mode styling"). */
  degraded?: boolean;
}

export function MapPanel({
  cityId,
  mode,
  tick,
  expanded,
  onToggleExpand,
  onSelect,
  selection,
  inspector,
  runId,
  weatherHourIndex,
  degraded = false,
}: MapPanelProps) {
  const { data: city } = useCityQuery(cityId);
  const { data: weather } = useWeatherQuery(cityId);
  const { data: welfare } = useWelfareQuery(runId);
  const [toggles, setToggles] = useState<MapLayerToggles>(() =>
    mode === "emergency" ? DEFAULT_TOGGLES_EMERGENCY : DEFAULT_TOGGLES_NORMAL,
  );
  const [togglesMode, setTogglesMode] = useState<MapMode>(mode);
  const [mapInstance, setMapInstance] = useState<MaplibreMapInstance | null>(null);
  const [mapIdle, setMapIdle] = useState(false);
  const [zoom, setZoom] = useState(TALLINN_ZOOM);
  const selectedCellId = selection?.kind === "cell" ? selection.id : null;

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

  const { selectCell, selectSite, selectFeeder } = useMapSelectionClicks(mapInstance, onSelect, cellsById, sitesById);

  // The IDW raster is a 96×96 canvas build — expensive enough that it must NOT redo on every tick
  // (S6 fix round item 4). It only actually depends on the city geometry, the weather forecast and
  // which forecast hour is selected, never on the tick-keyed simulation state below.
  const weatherRasterLayer = useMemo(() => {
    if (!city || !weather) return null;
    const points = weather.points.map((p) => ({ lon: p.lon, lat: p.lat, temp: p.temperature_2m[weatherHourIndex] ?? p.temperature_2m[0] }));
    const allTemps = weather.points.flatMap((p) => p.temperature_2m);
    return buildWeatherRasterLayer(points, asBboxTuple(city.bbox), Math.min(...allTemps), Math.max(...allTemps));
  }, [city, weather, weatherHourIndex]);

  const layers = useMemo(() => {
    if (!city) return [];
    const out: unknown[] = [];
    out.push(buildDistrictsLayer(districtFeatures));
    if (toggles.cells) {
      out.push(buildCellsLayer(cellFeatures, cellsById, cellState, mode, popMax, selectedCellId, selectCell));
    }
    if (toggles.flows && tick) {
      out.push(...buildFeederFlowsLayer(city.edges, cellsById, islands, tick, selectFeeder));
    }
    if (toggles.sites) {
      out.push(...buildSitesLayer(city.sites, expanded, zoom, toggles.chargers, selectSite));
    }
    out.push(...buildFixedMarkersLayers(mode, expanded));
    if (toggles.weather && weatherRasterLayer) out.push(weatherRasterLayer);
    if (toggles.welfare) {
      const welfareLayers = buildWelfareLayer(cellsById, welfare);
      if (welfareLayers) out.push(...welfareLayers);
    }
    return out;
  }, [city, cellFeatures, districtFeatures, cellsById, toggles, cellState, mode, popMax, selectedCellId, islands, selectCell, selectFeeder, selectSite, tick, expanded, zoom, weatherRasterLayer, welfare]);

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
      <MapPanelHeader
        expanded={expanded}
        cellCount={cellCount}
        districtCount={districtCount}
        population={population}
        summaryChip={summaryChip}
        essential={essential}
        islandCount={islands.length}
        darkCellCount={darkCellCount}
        fleet={fleet}
        gensets={gensets}
        onToggleExpand={onToggleExpand}
      />
      <div className="relative min-h-0 flex-1" data-degraded={degraded}>
        <MaplibreMap
          onLoad={(e: MapEvent) => {
            setMapInstance(e.target);
            setZoom(e.target.getZoom());
          }}
          onZoom={(e: MapEvent) => setZoom(e.target.getZoom())}
          mapStyle={initialBasemapStyle()}
          initialViewState={{ longitude: TALLINN_CENTER[0], latitude: TALLINN_CENTER[1], zoom: TALLINN_ZOOM }}
          style={{ width: "100%", height: "100%", filter: degraded ? "grayscale(0.85) contrast(1.05)" : undefined }}
          attributionControl={false}
        >
          <DeckOverlay layers={layers} onHover={handleHover} />
        </MaplibreMap>
        {degraded && (
          <span className="pointer-events-none absolute left-1/2 top-3 z-10 -translate-x-1/2 rounded-[var(--radius-sm)] border border-status-crit bg-console-panel/95 px-2 py-1 text-[10.5px] font-medium text-status-crit">
            MANUAL MODE — SCADA link lost
          </span>
        )}
        <LayersBox toggles={toggles} onChange={(key, value) => setToggles((t) => ({ ...t, [key]: value }))} />
        <MapLegend mode={mode} expanded={expanded} showWelfare={toggles.welfare} />
        {inspector}
        <ProposalStack runId={runId} />
        {hover && <MapHoverCard x={hover.x} y={hover.y} content={hover.content} />}
        <span className="absolute bottom-1 right-2 text-[8.5px] text-console-ink-3">
          © Esri, HERE, Garmin, OpenStreetMap contributors
        </span>
      </div>
    </div>
  );
}
