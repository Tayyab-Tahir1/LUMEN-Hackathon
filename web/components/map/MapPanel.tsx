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
import { useHubsQuery } from "@/lib/api/queriesS8/hubs";
import { buildHubsLayer } from "@/lib/map/hubMarkers";
import { initialBasemapStyle, isOfflineMode, TALLINN_CENTER, TALLINN_ZOOM } from "@/lib/map/basemap";
import { useVerifiedVectorUpgrade } from "@/lib/map/useVerifiedVectorUpgrade";
import {
  buildCellsLayer,
  buildDistrictsLayer,
  buildSitesLayer,
  buildFeederFlowsLayer,
  buildFixedMarkersLayers,
  hasRegistryTransportSites,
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
import { cellStateSelector, essentialServedSelector, gensetFleetSelector, fleetStripSelector, v2gFlexibilityKwSelector } from "@/lib/store/selectors";
import type { TickRecord } from "@/lib/store/ringBuffer";
import { asBboxTuple } from "@/lib/api/guards";
import { formatMw } from "@/lib/format";
import type { Selection } from "@/lib/console/selection";
import type { components } from "@/lib/api/types";

type DerInventoryResponse = components["schemas"]["DerInventoryResponse"];
import { LayersBox } from "./LayersBox";
import { MapLegend } from "./MapLegend";
import { MapHoverCard } from "./MapHoverCard";
import { MapPanelHeader } from "./MapPanelHeader";
import { ProposalStack } from "@/components/console/agent/ProposalStack";

function DeckOverlay({
  layers,
  onHover,
  onReady,
}: {
  layers: unknown[];
  onHover: (info: PickingInfo) => void;
  /** Hands the live overlay to the parent (only used by the NEXT_PUBLIC_E2E test hook, for `pickObject`). */
  onReady?: (overlay: MapboxOverlay) => void;
}) {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const overlay = useControl<MapboxOverlay>(() => new MapboxOverlay({ interleaved: false, layers: layers as any[], onHover }));
  useEffect(() => {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    overlay.setProps({ layers: layers as any[], onHover });
  }, [overlay, layers, onHover]);
  useEffect(() => {
    onReady?.(overlay);
  }, [overlay, onReady]);
  return null;
}

const HOVER_DELAY_MS = 150;

/** Test-only global hook (S9 fix, docs/briefs/S9-lumen-demo.md item 4): exposes deterministic
 * screen coordinates for a given cell id so Playwright can click a known cell instead of the
 * blind centre of the map (flaky when sites/markers happen to sit under that pixel). Only wired
 * up when `NEXT_PUBLIC_E2E=1`, so it never ships into the real demo build. */
declare global {
  interface Window {
    __lumenTest?: {
      /** Screen coordinates (viewport-relative, matching Playwright's `page.mouse.click`) for a
       * cell's centroid, or `null` if the cell is unknown or the map hasn't mounted yet. */
      cellScreenXY: (cellId: string) => { x: number; y: number } | null;
      /** The cell nearest the map's fixed initial centre, skipping any cell whose centroid sits
       * under a site marker (fixed markers -- hospitals, transport hubs, shelters -- render
       * unconditionally, not gated by the "Sites" toggle, and win the click over the cell polygon
       * beneath them) — deterministic across runs since it depends only on the committed twin
       * geometry, not on render timing or icon density. */
      centerCellId: () => string | null;
    };
  }
}

const isE2E = process.env.NEXT_PUBLIC_E2E === "1";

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
  /** Run-invariant DER inventory for this city/scenario, for the normal-mode summary chip's real
   * per-city V2G flexibility figure (`undefined` while loading). */
  ders?: DerInventoryResponse;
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
  ders,
  weatherHourIndex,
  degraded = false,
}: MapPanelProps) {
  const { data: city } = useCityQuery(cityId);
  const { data: weather } = useWeatherQuery(cityId);
  const { data: welfare } = useWelfareQuery(runId);
  const { data: hubsResponse } = useHubsQuery(runId);
  const [toggles, setToggles] = useState<MapLayerToggles>(() =>
    mode === "emergency" ? DEFAULT_TOGGLES_EMERGENCY : DEFAULT_TOGGLES_NORMAL,
  );
  const [togglesMode, setTogglesMode] = useState<MapMode>(mode);
  const [mapInstance, setMapInstance] = useState<MaplibreMapInstance | null>(null);
  const overlayRef = useRef<MapboxOverlay | null>(null);
  const handleOverlayReady = useCallback((overlay: MapboxOverlay) => {
    overlayRef.current = overlay;
  }, []);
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

  // `initialViewState` below is a fixed, hand-tuned Tallinn framing and only ever applies once, at
  // mount (react-map-gl semantics) -- switching to a different city pack must refit the view to
  // THAT city's own bbox instead of leaving the map centred on Tallinn (S8 city-picker follow-up
  // item 1). Skips exactly one refit -- the very first Tallinn city this panel ever renders -- so
  // the hand-tuned initial framing above isn't immediately overwritten by a bbox-derived one on
  // ordinary Tallinn page load. A page loaded directly on a non-Tallinn city (a shared `?city=`
  // link, or this very screenshot script) must NOT skip its first fit: `initialViewState` is still
  // Tallinn's hand-tuned center regardless of which city `cityId` names, so without this the map
  // would silently stay parked over Estonia while deck.gl draws Helsinki/Valencia's real-world cell
  // geometry nowhere near the visible viewport -- caught via a Valencia screenshot that showed
  // Tallinn's own place-name tiles under Valencia's cells.
  const hasRunFitEffectRef = useRef(false);
  useEffect(() => {
    if (!mapInstance || !city) return;
    const isFirstRun = !hasRunFitEffectRef.current;
    hasRunFitEffectRef.current = true;
    // Only the very first run, and only when it's Tallinn, reuses the hand-tuned initial framing --
    // every other case (a later switch back to Tallinn included) must actively re-fit, since the
    // map may currently be sitting over a different city's location entirely.
    if (isFirstRun && cityId === "tallinn") return;
    const [west, south, east, north] = asBboxTuple(city.bbox);
    mapInstance.fitBounds(
      [
        [west, south],
        [east, north],
      ],
      { padding: 48, duration: 800 },
    );
  }, [mapInstance, city, cityId]);

  // Reset layer toggles to the mode's defaults when the mode itself changes (not on every render) —
  // a render-phase state adjustment rather than an effect, per React's "adjusting state on prop change" guidance.
  if (mode !== togglesMode) {
    setTogglesMode(mode);
    setToggles(mode === "emergency" ? DEFAULT_TOGGLES_EMERGENCY : DEFAULT_TOGGLES_NORMAL);
  }

  // The offline tile cache (`public/basemap/`) was only ever populated for Tallinn's zoom 10-13
  // extent (S6) -- offline mode on any other city would silently paint blank/wrong tiles, so it
  // falls back to the online raster (same watchdog-guarded vector-upgrade path every city already
  // uses) with a visible notice instead (S8 city-picker follow-up item 3).
  const offlineTilesAvailable = isOfflineMode() && cityId === "tallinn";
  const offlineRequestedButUnavailable = isOfflineMode() && cityId !== "tallinn";

  // Starts on the always-working Esri raster; upgrades to the OpenFreeMap vector style only once a
  // real tile-loaded event confirms it, reverting on a 6s watchdog or a map error. See S5 fix item 1.
  useVerifiedVectorUpgrade(mapInstance, !offlineTilesAvailable);

  // Geometry -> GeoJSON conversion depends only on `city`, never on tick/mode/toggles/selection —
  // memoised separately so picking a cell or advancing playback doesn't rebuild every feature. (S5 fix hygiene.)
  const cellFeatures = useMemo(() => buildCellFeatures(city?.cells ?? []), [city]);
  const districtFeatures = useMemo(() => buildDistrictFeatures(city?.districts ?? []), [city]);
  const cellsById = useMemo(() => new Map((city?.cells ?? []).map((c) => [c.id, c])), [city]);
  const sitesById = useMemo(() => new Map((city?.sites ?? []).map((s) => [s.id, s])), [city]);
  const popMax = useMemo(() => Math.max(1, ...(city?.cells ?? []).map((c) => c.population_estimate)), [city]);

  // `window.__lumenTest` (S9 fix, item 4 above): re-registered whenever the map instance or the
  // cell lookup changes so it always reflects the live map, never a stale closure.
  useEffect(() => {
    if (!isE2E) return;
    window.__lumenTest = {
      cellScreenXY: (cellId: string) => {
        if (!mapInstance) return null;
        const cell = cellsById.get(cellId);
        if (!cell) return null;
        const rect = mapInstance.getContainer().getBoundingClientRect();
        const point = mapInstance.project([cell.centroid_lon, cell.centroid_lat]);
        return { x: rect.left + point.x, y: rect.top + point.y };
      },
      centerCellId: () => {
        // Deterministic AND verified: walk cells from the map's fixed centre outwards and return the
        // first whose projected centroid deck.gl itself would pick as that cell polygon. Anything
        // that would win the click instead (site icons, their invisible 12 px hit targets, the
        // always-on fixed markers, a neighbouring cell for a non-convex polygon) is rejected by the
        // same picking pass the real click goes through, so the test clicks what it thinks it clicks.
        const overlay = overlayRef.current;
        if (!mapInstance || !overlay) return null;
        const container = mapInstance.getContainer();
        const width = container.clientWidth;
        const height = container.clientHeight;
        const ranked = [...cellsById.values()]
          .map((cell) => {
            const dx = cell.centroid_lon - TALLINN_CENTER[0];
            const dy = cell.centroid_lat - TALLINN_CENTER[1];
            return { cell, distSq: dx * dx + dy * dy };
          })
          .sort((p, q) => p.distSq - q.distSq);
        for (const { cell } of ranked) {
          const point = mapInstance.project([cell.centroid_lon, cell.centroid_lat]);
          if (point.x < 0 || point.y < 0 || point.x > width || point.y > height) continue;
          const info = overlay.pickObject({ x: point.x, y: point.y, radius: 0 });
          const pickedId = (info?.object as { properties?: { id?: string } } | undefined)?.properties?.id;
          if (info?.layer?.id === "cells" && pickedId === cell.id) return cell.id;
        }
        return null;
      },
    };
    return () => {
      delete window.__lumenTest;
    };
  }, [mapInstance, cellsById, sitesById]);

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
    out.push(...buildFixedMarkersLayers(mode, expanded, hasRegistryTransportSites(city.sites)));
    if (toggles.weather && weatherRasterLayer) out.push(weatherRasterLayer);
    if (toggles.welfare) {
      const welfareLayers = buildWelfareLayer(cellsById, welfare);
      if (welfareLayers) out.push(...welfareLayers);
    }
    if (mode === "emergency" && hubsResponse) {
      out.push(...buildHubsLayer(hubsResponse.hubs, cellsById, expanded));
    }
    return out;
  }, [
    city,
    cellFeatures,
    districtFeatures,
    cellsById,
    toggles,
    cellState,
    mode,
    popMax,
    selectedCellId,
    islands,
    selectCell,
    selectFeeder,
    selectSite,
    tick,
    expanded,
    zoom,
    weatherRasterLayer,
    welfare,
    hubsResponse,
  ]);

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
  // Was a hardcoded "21.4 MW" literal regardless of city -- caught because Helsinki and Valencia's
  // screenshots showed the identical figure despite very different DER inventories (supervisor
  // follow-up). Omitted (not a fake "0.0 MW") while `ders` hasn't loaded yet.
  const v2gFlexibilityKw = v2gFlexibilityKwSelector(ders);
  const summaryChip =
    mode === "emergency"
      ? `${islands.length} island${islands.length === 1 ? "" : "s"}${forcedOffCount ? ` · ${forcedOffCount} cells rotation-on` : ""}`
      : `all cells energised${v2gFlexibilityKw != null ? ` · ${formatMw(v2gFlexibilityKw)} V2G flexibility` : ""}`;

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
          mapStyle={initialBasemapStyle(offlineTilesAvailable)}
          initialViewState={{ longitude: TALLINN_CENTER[0], latitude: TALLINN_CENTER[1], zoom: TALLINN_ZOOM }}
          style={{ width: "100%", height: "100%", filter: degraded ? "grayscale(0.85) contrast(1.05)" : undefined }}
          attributionControl={false}
        >
          <DeckOverlay onReady={handleOverlayReady} layers={layers} onHover={handleHover} />
        </MaplibreMap>
        {degraded && (
          <span className="pointer-events-none absolute left-1/2 top-3 z-10 -translate-x-1/2 rounded-[var(--radius-sm)] border border-status-crit bg-console-panel/95 px-2 py-1 text-[10.5px] font-medium text-status-crit">
            MANUAL MODE — SCADA link lost
          </span>
        )}
        {offlineRequestedButUnavailable && (
          <span className="pointer-events-none absolute left-1/2 top-3 z-10 -translate-x-1/2 rounded-[var(--radius-sm)] border border-status-warn bg-console-panel/95 px-2 py-1 text-[10.5px] font-medium text-status-warn">
            No offline tiles for {city?.name ?? "this city"} — using online basemap
          </span>
        )}
        <LayersBox toggles={toggles} onChange={(key, value) => setToggles((t) => ({ ...t, [key]: value }))} />
        <MapLegend mode={mode} expanded={expanded} showWelfare={toggles.welfare} zoom={zoom} />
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
