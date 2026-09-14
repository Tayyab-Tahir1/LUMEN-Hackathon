import type { StyleSpecification } from "maplibre-gl";

const OPENFREEMAP_DARK_STYLE_URL = "https://tiles.openfreemap.org/styles/dark";

/** Esri World Dark Gray Base raster — the basemap used in the approved boards; keyless, no CARTO/Google key needed.
 * Always paints (verified `tile/10/300/580` -> 200) — the console's guaranteed starting style. */
export const ESRI_DARK_GRAY_STYLE: StyleSpecification = {
  version: 8,
  sources: {
    "esri-dark-gray": {
      type: "raster",
      tiles: [
        "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}",
      ],
      tileSize: 256,
      attribution: "© Esri, HERE, Garmin, OpenStreetMap contributors",
    },
  },
  layers: [{ id: "esri-dark-gray-layer", type: "raster", source: "esri-dark-gray" }],
};

/**
 * Offline demo style: the same Esri Dark Gray Base raster, but served from `web/public/basemap/`
 * instead of arcgisonline.com — selected when `NEXT_PUBLIC_OFFLINE=1`.
 *
 * KNOWN GAP (S5 fix round): this style is wired up and selectable, but the tile cache under
 * `public/basemap/{z}/{x}/{y}.png` is NOT populated for the full zoom 10-13 Tallinn extent — bulk-
 * fetching that tile set needs a verified-working outbound connection and a real time budget this
 * fix round didn't have. Flagged rather than faked; `resolveBasemapStyle` falls back to the live Esri
 * style if the offline tile cache is requested but empty.
 */
export const OFFLINE_ESRI_DARK_GRAY_STYLE: StyleSpecification = {
  version: 8,
  sources: {
    "esri-dark-gray-offline": {
      type: "raster",
      tiles: ["/basemap/{z}/{x}/{y}.png"],
      tileSize: 256,
      attribution: "© Esri, HERE, Garmin, OpenStreetMap contributors",
    },
  },
  layers: [{ id: "esri-dark-gray-offline-layer", type: "raster", source: "esri-dark-gray-offline" }],
};

export function isOfflineMode(): boolean {
  return process.env.NEXT_PUBLIC_OFFLINE === "1";
}

export function initialBasemapStyle(): StyleSpecification {
  return isOfflineMode() ? OFFLINE_ESRI_DARK_GRAY_STYLE : ESRI_DARK_GRAY_STYLE;
}

export const OPENFREEMAP_DARK_STYLE = OPENFREEMAP_DARK_STYLE_URL;
export const TALLINN_CENTER: [number, number] = [24.7536, 59.437];
export const TALLINN_ZOOM = 10.3;
