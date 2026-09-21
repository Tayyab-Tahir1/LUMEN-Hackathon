import { GeoJsonLayer, ScatterplotLayer, LineLayer, IconLayer, TextLayer, BitmapLayer } from "@deck.gl/layers";
import { PathStyleExtension } from "@deck.gl/extensions";
import type { Feature, Geometry } from "geojson";
import type { components } from "@/lib/api/types";
import { cellFillForState, hexToRgba, MAP_COLOR, TIER_COLOR } from "@/lib/colors";
import type { CellStateMap } from "@/lib/store/selectors";
import type { TickRecord } from "@/lib/store/ringBuffer";
import { GRID_POINTS, DEPOTS, TRANSPORT_POINTS } from "./fixedMarkers";
import { ATLAS_PX, markerIconUrl, strokeOnlyIconUrl, arrowIconUrl, type MarkerIconSpec } from "./siteGlyphs";
import { siteMarkerSpec, smallTierMarkerSpec, transportMarkerSpec, TRANSPORT_KIND_SET, DEFENCE_SPEC, dedupeDefenceSites } from "./siteMarkerSpec";
import { allIslandFlowSegments } from "./islandFlows";
import { idwGrid, buildWeatherCanvas, type WeatherPoint } from "./weatherRaster";

type Cell = components["schemas"]["Cell"];
type District = components["schemas"]["District"];
type Site = components["schemas"]["Site"];
type FeederEdge = components["schemas"]["FeederEdge"];
type IslandRecord = components["schemas"]["IslandRecord"];
type WelfareResponse = components["schemas"]["WelfareResponse"];

/** Marker sizes (console / expanded, px) per the "Site markers" table in docs/design/README.md. */
const T0_ICON_SIZE = { console: 12, expanded: 15 };
const SQUARE_ICON_SIZE = { console: 14, expanded: 17 };
/** pharmacy/fuel/supermarket/industrial/charger: "hidden | shown at zoom ≥ 13", 10 px. */
const SMALL_TIER_ICON_SIZE = 10;
const SMALL_TIER_MIN_ZOOM = 13;
/** "Hit target is at least 24 px regardless of glyph size" — a shared invisible pickable layer under
 * every site/shelter icon, radius 12 px (24 px diameter), rather than growing the visible glyphs. */
const HIT_TARGET_RADIUS_PX = 12;
/** T1 shelter house glyph at expanded zoom ("stroke-only house 9 px expanded" per the site-marker
 * table); the plain 4.4 px dot (already matching spec) stays for the unexpanded console view. */
const SHELTER_HOUSE_ICON_PX = 9;

/** True once `city.sites` carries at least one S8 transport-hub kind (see `TRANSPORT_KIND_SET`). */
export function hasRegistryTransportSites(sites: Site[]): boolean {
  return sites.some((s) => TRANSPORT_KIND_SET.has(s.kind));
}

export type MapMode = "emergency" | "normal";

export interface MapLayerToggles {
  cells: boolean;
  sites: boolean;
  islands: boolean;
  flows: boolean;
  evAvailability: boolean;
  chargers: boolean;
  weather: boolean;
  feeders: boolean;
  /** Per-cell resident check-in markers (S7 fix round item 14) -- additive to the bottom Welfare
   * tab, not a replacement; the tab still has the full worklist with notes. */
  welfare: boolean;
}

export const DEFAULT_TOGGLES_EMERGENCY: MapLayerToggles = {
  cells: true,
  sites: true,
  islands: true,
  flows: true,
  evAvailability: false,
  chargers: false,
  weather: false,
  feeders: false,
  welfare: true,
};

export const DEFAULT_TOGGLES_NORMAL: MapLayerToggles = {
  cells: true,
  sites: true,
  islands: false,
  flows: false,
  evAvailability: true,
  chargers: false,
  weather: false,
  feeders: false,
  welfare: false,
};

export type CellFeature = Feature<Geometry, { id: string }>;
export type DistrictFeature = Feature<Geometry, { id: string }>;

/** Pure geometry -> GeoJSON conversion — memoise on `city` only, it never depends on tick/mode/toggles. */
export function buildCellFeatures(cells: Cell[]): CellFeature[] {
  return cells.map((cell) => ({
    type: "Feature",
    geometry: cell.polygon as unknown as Geometry,
    properties: { id: cell.id },
  }));
}

export function buildDistrictFeatures(districts: District[]): DistrictFeature[] {
  return districts.map((d) => ({
    type: "Feature",
    geometry: d.polygon as unknown as Geometry,
    properties: { id: d.id },
  }));
}

export function buildCellsLayer(
  cellFeatures: CellFeature[],
  cellsById: Map<string, Cell>,
  cellState: CellStateMap,
  mode: MapMode,
  popMax: number,
  selectedId: string | null,
  onClick: (cellId: string) => void,
) {
  return new GeoJsonLayer({
    id: "cells",
    data: cellFeatures,
    pickable: true,
    stroked: true,
    filled: true,
    getFillColor: (f: CellFeature) => {
      if (mode === "normal") {
        const cell = cellsById.get(f.properties.id);
        const q = cell ? Math.min(1, (cell.population_estimate / popMax) * 1.4) : 0;
        return hexToRgba("#8ad6ea", 0.08 + 0.42 * q);
      }
      const state = cellState[f.properties.id] ?? "dark";
      const { hex, alpha } = cellFillForState(state);
      return hexToRgba(hex, alpha);
    },
    getLineColor: (f: CellFeature) => {
      if (f.properties.id === selectedId) return hexToRgba(MAP_COLOR.selected, 0.9);
      const state = cellState[f.properties.id] ?? "dark";
      const { stroke } = cellFillForState(state);
      return hexToRgba(stroke, 0.9);
    },
    getLineWidth: (f: CellFeature) => (f.properties.id === selectedId ? 2 : 0.8),
    lineWidthUnits: "pixels",
    onClick: (info) => info.object && onClick((info.object as CellFeature).properties.id),
    updateTriggers: {
      getFillColor: [cellState, mode],
      getLineColor: [selectedId, cellState],
      getLineWidth: [selectedId],
    },
  });
}

export function buildDistrictsLayer(districtFeatures: DistrictFeature[]) {
  return new GeoJsonLayer({
    id: "districts",
    data: districtFeatures,
    stroked: true,
    filled: false,
    getLineColor: hexToRgba(MAP_COLOR.districtDashed, 0.9),
    getLineWidth: 1,
    lineWidthUnits: "pixels",
    getDashArray: [3, 3],
    extensions: [new PathStyleExtension({ dash: true })],
  });
}

interface IconDatum {
  id: string;
  lon: number;
  lat: number;
  spec: MarkerIconSpec;
  sizePx: number;
}

function iconLayer(id: string, data: IconDatum[], onClick?: (d: IconDatum) => void) {
  return new IconLayer<IconDatum>({
    id,
    data,
    pickable: !!onClick,
    getPosition: (d) => [d.lon, d.lat],
    getIcon: (d) => ({ id: `${d.spec.kind}|${d.spec.shape}|${d.spec.bg}|${d.spec.ink}`, url: markerIconUrl(d.spec), width: ATLAS_PX, height: ATLAS_PX }),
    getSize: (d) => d.sizePx,
    sizeUnits: "pixels",
    onClick: onClick ? (info) => info.object && onClick(info.object) : undefined,
  });
}

interface HitTargetDatum {
  id: string;
  lon: number;
  lat: number;
}

/** Shared invisible pickable layer so every site/shelter marker has at least a 24 px hit target
 * regardless of its visual glyph size (docs/design/README.md's "Hit target is at least 24 px"). */
function hitTargetLayer(id: string, data: HitTargetDatum[], onClick: (siteId: string) => void) {
  return new ScatterplotLayer<HitTargetDatum>({
    id,
    data,
    pickable: true,
    getPosition: (d) => [d.lon, d.lat],
    getRadius: HIT_TARGET_RADIUS_PX,
    radiusUnits: "pixels",
    getFillColor: [0, 0, 0, 0],
    stroked: false,
    onClick: (info) => info.object && onClick((info.object as HitTargetDatum).id),
  });
}

/**
 * T0/T0-D site pictograms, T1 shelters (dot at console zoom, stroke-only house at expanded zoom),
 * pharmacy/fuel/supermarket/industrial/charger small-tier pictograms and transport hubs (airport,
 * port, rail/bus terminal, tram depot — zoom ≥ 13 only, charger gated additionally on the Chargers
 * layer toggle) — see the "Site markers" table in docs/design/README.md. A shared invisible
 * hit-target layer guarantees a ≥ 24 px click/hover target for every marker here regardless of its
 * drawn size; transport hubs share the `sites-icons`/`sites-hit-target` layer ids so they pick up
 * the existing `siteHoverContent` hover card for free.
 */
export function buildSitesLayer(sites: Site[], expanded: boolean, zoom: number, chargersEnabled: boolean, onClick: (siteId: string) => void) {
  const circleSize = expanded ? T0_ICON_SIZE.expanded : T0_ICON_SIZE.console;
  const squareSize = expanded ? SQUARE_ICON_SIZE.expanded : SQUARE_ICON_SIZE.console;

  const iconData: IconDatum[] = [];
  const hitTargets: HitTargetDatum[] = [];
  for (const s of sites) {
    const spec = siteMarkerSpec(s);
    if (spec) {
      iconData.push({ id: s.id, lon: s.lon, lat: s.lat, spec, sizePx: circleSize });
      hitTargets.push({ id: s.id, lon: s.lon, lat: s.lat });
    }
  }
  for (const s of dedupeDefenceSites(sites)) {
    iconData.push({ id: `defence-${s.cell_id}`, lon: s.lon, lat: s.lat, spec: DEFENCE_SPEC, sizePx: squareSize });
  }

  const smallTierIconData: IconDatum[] = [];
  const transportSites: Site[] = [];
  if (zoom >= SMALL_TIER_MIN_ZOOM) {
    for (const s of sites) {
      if (s.kind === "charger" && !chargersEnabled) continue;
      const spec = smallTierMarkerSpec(s);
      if (!spec) continue;
      smallTierIconData.push({ id: s.id, lon: s.lon, lat: s.lat, spec, sizePx: SMALL_TIER_ICON_SIZE });
      hitTargets.push({ id: s.id, lon: s.lon, lat: s.lat });
    }
    for (const s of sites) {
      const spec = transportMarkerSpec(s);
      if (!spec) continue;
      transportSites.push(s);
      iconData.push({ id: s.id, lon: s.lon, lat: s.lat, spec, sizePx: squareSize });
      hitTargets.push({ id: s.id, lon: s.lon, lat: s.lat });
    }
  }

  const shelters = sites.filter((s) => s.tier === "T1");
  for (const s of shelters) hitTargets.push({ id: s.id, lon: s.lon, lat: s.lat });

  const layers: unknown[] = [iconLayer("sites-icons", iconData), iconLayer("sites-small-tier", smallTierIconData)];

  if (expanded && transportSites.length > 0) {
    layers.push(
      new TextLayer<Site>({
        id: "sites-transport-labels",
        data: transportSites,
        getPosition: (s: Site) => [s.lon, s.lat],
        getText: (s: Site) => s.name,
        getColor: hexToRgba("#9aa6b6", 1),
        getSize: 8.5,
        sizeUnits: "pixels",
        fontFamily: '"IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace',
        getPixelOffset: [0, squareSize + 8],
        background: true,
        getBackgroundColor: hexToRgba("#0f1216", 0.7),
        backgroundPadding: [3, 1],
      }),
    );
  }

  if (expanded) {
    layers.push(
      new IconLayer<Site>({
        id: "sites-shelters",
        data: shelters,
        pickable: true,
        getPosition: (s: Site) => [s.lon, s.lat],
        getIcon: () => ({ id: "shelter-house", url: strokeOnlyIconUrl("shelter", TIER_COLOR.T1), width: 24, height: 24 }),
        getSize: SHELTER_HOUSE_ICON_PX,
        sizeUnits: "pixels",
      }),
    );
  } else {
    layers.push(
      new ScatterplotLayer({
        id: "sites-shelters",
        data: shelters,
        pickable: true,
        getPosition: (s: Site) => [s.lon, s.lat],
        getFillColor: hexToRgba(TIER_COLOR.T1, 0.8),
        getRadius: 2.2,
        radiusUnits: "pixels",
      }),
    );
  }

  layers.push(hitTargetLayer("sites-hit-target", hitTargets, onClick));
  return layers;
}

const WEATHER_GRID_RESOLUTION = 96;

/**
 * Normal-mode "Weather" layer: an IDW-interpolated temperature raster over the city bbox at one hour
 * of the 72 h forecast, rendered as a `BitmapLayer` (docs/briefs/S6-lumen-web.md item 3). `bbox` is
 * `City.bbox`, `[west, south, east, north]` (`CITY_BBOXES` in `sim/lumen_sim/data/overpass.py`).
 */
export function buildWeatherRasterLayer(points: WeatherPoint[], bbox: [number, number, number, number], minTemp: number, maxTemp: number) {
  if (points.length === 0 || typeof document === "undefined") return null;
  const [west, south, east, north] = bbox;
  const grid = idwGrid(points, bbox, WEATHER_GRID_RESOLUTION, WEATHER_GRID_RESOLUTION);
  const canvas = buildWeatherCanvas(grid, WEATHER_GRID_RESOLUTION, WEATHER_GRID_RESOLUTION, minTemp, maxTemp);
  return new BitmapLayer({
    id: "weather-raster",
    image: canvas,
    bounds: [west, south, east, north],
  });
}

/**
 * Island-internal feeder flows: for each island, a directed BFS tree from the anchor outward over
 * that island's own undamaged internal edges only — see `islandFlows.ts` for the full rationale (this
 * replaces the S5 round-2 version, which unioned every island's members into one set, so it drew ties
 * between cells in DIFFERENT islands too, and filtered on the static, always-true `FeederEdge.energised`
 * baseline flag instead of the tick's real `damaged_edges` — together the reason round 2's screenshot
 * showed nearly every feeder edge in the city as one thick uniform line).
 */
export function buildFeederFlowsLayer(
  edges: FeederEdge[],
  cellsById: Map<string, Cell>,
  islands: IslandRecord[],
  tick: TickRecord,
  onClick?: (a: string, b: string) => void,
) {
  const essentialKwByCell = new Map<string, number>();
  for (const c of tick.cells) {
    essentialKwByCell.set(c.cell_id, (essentialKwByCell.get(c.cell_id) ?? 0) + c.essential_served_kw + c.essential_shed_kw);
  }
  const segments = allIslandFlowSegments(islands, edges, tick.damaged_edges, cellsById, essentialKwByCell);

  const lines = new LineLayer({
    id: "feeder-flows",
    data: segments,
    pickable: true,
    getSourcePosition: (s) => s.sourcePos,
    getTargetPosition: (s) => s.targetPos,
    getColor: hexToRgba(MAP_COLOR.feederFlow, 0.95),
    getWidth: (s) => s.widthPx,
    widthUnits: "pixels",
    onClick: onClick ? (info) => info.object && onClick(info.object.a, info.object.b) : undefined,
  });

  const arrows = new IconLayer({
    id: "feeder-flow-arrows",
    data: segments,
    getPosition: (s) => s.targetPos,
    getIcon: () => ({ id: "arrow", url: arrowIconUrl(), width: 24, height: 24, anchorX: 18, mask: true }),
    getSize: (s) => 6 + s.widthPx,
    sizeUnits: "pixels",
    getAngle: (s) => -s.angleDeg,
    getColor: hexToRgba(MAP_COLOR.feederFlow, 0.95),
  });

  return [lines, arrows];
}

interface LabelDatum {
  lon: number;
  lat: number;
  text: string;
}

/**
 * Grid supply points (bolt, de-energised look in emergency mode) and bus depots — real pictograms
 * ported from `GLYPHS`/`fixed_markers()` in build_realmap.py, replacing the plain coloured dots from
 * S5 round 1/2. Labels (mono 8.5px, INK2) appear under these markers on the expanded map only, per
 * docs/design/README.md.
 *
 * `hasRegistrySites` — S8: once the site registry carries real transport-hub sites (airport, port,
 * rail/bus terminal, tram depot; `buildSitesLayer` draws those, zoom ≥ 13), the indicative
 * `TRANSPORT_POINTS` placeholders here are redundant and are skipped. Pass `false` (or omit) while a
 * preset's registry has none yet, so the map isn't left with no transport markers at all mid-rollout.
 */
export function buildFixedMarkersLayers(mode: MapMode, expanded: boolean, hasRegistryTransportSites = false) {
  const squareSize = expanded ? SQUARE_ICON_SIZE.expanded : SQUARE_ICON_SIZE.console;
  const gridSpec: MarkerIconSpec =
    mode === "emergency"
      ? { kind: "grid", shape: "square", bg: "#2a3140", ink: "#7c8797", outline: "#e0474a" }
      : { kind: "grid", shape: "square", bg: "#e6eaf0", ink: "#0f1216", outline: "#0f1216" };
  const depotSpec: MarkerIconSpec = { kind: "bus", shape: "square", bg: "#4db5d6", ink: "#0f1216" };

  const iconData: IconDatum[] = [
    ...GRID_POINTS.map((d) => ({ id: `grid-${d.name}`, lon: d.lon, lat: d.lat, spec: gridSpec, sizePx: squareSize })),
    ...DEPOTS.map((d) => ({ id: `depot-${d.name}`, lon: d.lon, lat: d.lat, spec: depotSpec, sizePx: squareSize })),
    ...(hasRegistryTransportSites
      ? []
      : TRANSPORT_POINTS.map((d) => ({
          id: `transport-${d.name}`,
          lon: d.lon,
          lat: d.lat,
          spec: { kind: d.kind, shape: "square" as const, bg: TIER_COLOR[d.tier], ink: "#ffffff" },
          sizePx: squareSize,
        }))),
  ];
  const markers = iconLayer("fixed-markers", iconData);
  if (!expanded) return [markers];

  const labelData: LabelDatum[] = [
    ...GRID_POINTS.map((d) => ({ lon: d.lon, lat: d.lat, text: `110 kV · ${d.name}` })),
    ...DEPOTS.map((d) => ({ lon: d.lon, lat: d.lat, text: d.name })),
    ...(hasRegistryTransportSites ? [] : TRANSPORT_POINTS.map((d) => ({ lon: d.lon, lat: d.lat, text: d.name }))),
  ];
  const labels = new TextLayer<LabelDatum>({
    id: "fixed-marker-labels",
    data: labelData,
    getPosition: (d) => [d.lon, d.lat],
    getText: (d) => d.text,
    getColor: hexToRgba("#9aa6b6", 1),
    getSize: 8.5,
    sizeUnits: "pixels",
    fontFamily: '"IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace',
    getPixelOffset: [0, squareSize + 8],
    background: true,
    getBackgroundColor: hexToRgba("#0f1216", 0.7),
    backgroundPadding: [3, 1],
  });
  return [markers, labels];
}

interface WelfareDatum {
  cellId: string;
  lon: number;
  lat: number;
  needHelp: number;
  ok: number;
  outage: number;
  volunteerEv: number;
  total: number;
  radiusPx: number;
}

export const WELFARE_MARKER_MIN_PX = 8;
export const WELFARE_MARKER_PER_COUNT_PX = 3;
export const WELFARE_MARKER_MAX_PX = 26;

const WELFARE_NEED_HELP_COLOR: [number, number, number] = [224, 71, 74];
const WELFARE_OUTAGE_COLOR: [number, number, number] = [201, 138, 6];
const WELFARE_OK_COLOR: [number, number, number] = [47, 168, 79];

/** Per-cell resident check-in markers (S7 fix round item 14, resized/labelled per fix round 2 item
 * 2) at the cell's own centroid: radius scales with that cell's total check-in count (`8 + 3px` per
 * check-in, capped at 26px, matching the site markers' pixel-based sizing), with the count drawn
 * as a label. Need-help renders as a ring (transparent fill, red stroke) so it reads as "open,
 * unresolved" rather than a solid blob; outage-only and ok/volunteer render filled amber/green.
 * Purely additive to the bottom Welfare tab (`WelfareTab.tsx`), which still has the full worklist
 * with notes -- this is a glanceable "where" to that tab's "who and why". */
export function buildWelfareLayer(
  cellsById: Map<string, Cell>,
  welfare: WelfareResponse | undefined,
): [ScatterplotLayer<WelfareDatum>, TextLayer<WelfareDatum>] | null {
  if (!welfare) return null;
  const data: WelfareDatum[] = [];
  for (const row of welfare.counts_by_cell) {
    const cell = cellsById.get(row.cell_id);
    if (!cell) continue;
    const total = row.ok + row.need_help + row.outage + row.volunteer_ev;
    if (total === 0) continue;
    data.push({
      cellId: row.cell_id,
      lon: cell.centroid_lon,
      lat: cell.centroid_lat,
      needHelp: row.need_help,
      ok: row.ok,
      outage: row.outage,
      volunteerEv: row.volunteer_ev,
      total,
      radiusPx: Math.min(WELFARE_MARKER_MAX_PX, WELFARE_MARKER_MIN_PX + WELFARE_MARKER_PER_COUNT_PX * total),
    });
  }
  if (data.length === 0) return null;

  const dots = new ScatterplotLayer<WelfareDatum>({
    id: "welfare",
    data,
    pickable: true,
    getPosition: (d) => [d.lon, d.lat],
    getRadius: (d) => d.radiusPx,
    radiusUnits: "pixels",
    // A ring (alpha-0 fill, coloured stroke) for need-help; a filled dot otherwise -- ScatterplotLayer
    // has no per-object `filled` toggle, so the ring look comes from a transparent fill instead.
    getFillColor: (d) => (d.needHelp > 0 ? [...WELFARE_NEED_HELP_COLOR, 0] : d.outage > 0 ? [...WELFARE_OUTAGE_COLOR, 200] : [...WELFARE_OK_COLOR, 190]),
    stroked: true,
    getLineColor: (d) => (d.needHelp > 0 ? [...WELFARE_NEED_HELP_COLOR, 235] : [15, 18, 22, 220]),
    lineWidthUnits: "pixels",
    getLineWidth: (d) => (d.needHelp > 0 ? 2.5 : 1.5),
  });

  const counts = new TextLayer<WelfareDatum>({
    id: "welfare-counts",
    data,
    pickable: false,
    getPosition: (d) => [d.lon, d.lat],
    getText: (d) => String(d.total),
    getColor: (d) => (d.needHelp > 0 ? [...WELFARE_NEED_HELP_COLOR, 255] : [15, 18, 22, 255]),
    getSize: 10,
    sizeUnits: "pixels",
    fontFamily: '"IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace',
    fontWeight: 600,
    getTextAnchor: "middle",
    getAlignmentBaseline: "center",
  });

  return [dots, counts];
}
