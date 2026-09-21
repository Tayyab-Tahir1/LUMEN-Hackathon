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
 * The tile cache under `public/basemap/{z}/{x}/{y}.png` is populated for the full zoom 10-13 Tallinn
 * extent (118 tiles, ~950 KB) by `scripts/fetch-basemap-tiles.mjs` — the S5 fix round's flagged gap,
 * closed in S6. Re-run that script if the Esri source tiles ever need refreshing; it's a one-time,
 * online step, not part of the offline demo path itself.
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

/** `useOffline` defaults to `isOfflineMode()` but is overridable -- the offline tile cache is
 * Tallinn-only (S8 city-picker follow-up item 3), so a caller rendering another city passes
 * `false` explicitly even with `NEXT_PUBLIC_OFFLINE=1` set, rather than painting that city with
 * Tallinn's tiles or a blank raster. */
export function initialBasemapStyle(useOffline: boolean = isOfflineMode()): StyleSpecification {
  return useOffline ? OFFLINE_ESRI_DARK_GRAY_STYLE : ESRI_DARK_GRAY_STYLE;
}

export const OPENFREEMAP_DARK_STYLE = OPENFREEMAP_DARK_STYLE_URL;
export const TALLINN_CENTER: [number, number] = [24.7536, 59.437];
export const TALLINN_ZOOM = 10.3;
