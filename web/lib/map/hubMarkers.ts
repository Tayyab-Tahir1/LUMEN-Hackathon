import { IconLayer } from "@deck.gl/layers";
import { hexToRgba } from "@/lib/colors";
import { ATLAS_PX, markerIconUrl, type MarkerIconSpec } from "./siteGlyphs";
import type { HubRecord } from "@/lib/api/fixtures/s8/hubs";

const HUB_ICON_SIZE = { console: 14, expanded: 17 };
const POWERED_BG = "#2fa84f"; // status-good, per docs/design/README.md's status palette
const DARK_BG = "#e0474a"; // status-crit

interface HubCellLookup {
  centroid_lat: number;
  centroid_lon: number;
}

interface HubIconDatum {
  id: string;
  lon: number;
  lat: number;
  spec: MarkerIconSpec;
  sizePx: number;
}

/**
 * Resilience-hub markers for the console map (docs/briefs/S8-lumen-web.md item 4): the "shelter"
 * house glyph (same pictogram as the T1 shelter marker, `lib/map/siteGlyphs.ts`) on a status-toned
 * background — green when the hub's own cell is powered, red when dark — since a hub's power state
 * is the whole point of showing it here (a dark hub is exactly when mobile V2G supply matters).
 * `cellsById` resolves each hub's `cell_id` to a map position; a hub whose cell isn't in the twin
 * is silently skipped rather than crashing (defensive against a stale/fixture cell id).
 */
export function buildHubsLayer(hubs: HubRecord[], cellsById: Map<string, HubCellLookup>, expanded: boolean) {
  const sizePx = expanded ? HUB_ICON_SIZE.expanded : HUB_ICON_SIZE.console;
  const data: HubIconDatum[] = [];
  for (const hub of hubs) {
    const cell = cellsById.get(hub.cell_id);
    if (!cell) continue;
    const spec: MarkerIconSpec = {
      kind: "shelter",
      shape: "circle",
      bg: hub.powered ? POWERED_BG : DARK_BG,
      ink: "#ffffff",
    };
    data.push({ id: hub.hub_id, lon: cell.centroid_lon, lat: cell.centroid_lat, spec, sizePx });
  }

  return [
    new IconLayer<HubIconDatum>({
      id: "hubs",
      data,
      pickable: true,
      getPosition: (d) => [d.lon, d.lat],
      getIcon: (d) => ({ id: `hub|${d.spec.bg}`, url: markerIconUrl(d.spec), width: ATLAS_PX, height: ATLAS_PX }),
      getSize: (d) => d.sizePx,
      sizeUnits: "pixels",
      getColor: hexToRgba("#ffffff", 1),
    }),
  ];
}
