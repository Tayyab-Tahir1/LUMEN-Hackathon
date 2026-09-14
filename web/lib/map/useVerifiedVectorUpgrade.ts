import { useEffect, useRef, useState } from "react";
import type { Map as MaplibreMapInstance, MapSourceDataEvent, ErrorEvent } from "maplibre-gl";
import { ESRI_DARK_GRAY_STYLE, OPENFREEMAP_DARK_STYLE } from "./basemap";

export type BasemapTier = "esri" | "vector";

const UPGRADE_WATCHDOG_MS = 6000;

/**
 * Attempts to upgrade the map from the guaranteed-working Esri raster style to the OpenFreeMap
 * vector style, but only trusts a real tile-loaded signal (`sourcedata` with `isSourceLoaded`) —
 * not the style/sprite/TileJSON 200s, which all succeed even when no tile or glyph request ever
 * follows (the exact failure the S5 fix brief documented). Reverts to Esri if nothing confirms
 * within `UPGRADE_WATCHDOG_MS`, and on any `error` event from the vector style.
 */
export function useVerifiedVectorUpgrade(map: MaplibreMapInstance | null, enabled: boolean): BasemapTier {
  const [tier, setTier] = useState<BasemapTier>("esri");
  const attempted = useRef(false);

  useEffect(() => {
    if (!map || !enabled || attempted.current) return;
    attempted.current = true;

    let settled = false;

    const revertToEsri = (reason: string) => {
      if (settled) return;
      settled = true;
      console.warn(`[basemap] reverting to Esri raster: ${reason}`);
      map.setStyle(ESRI_DARK_GRAY_STYLE);
      setTier("esri");
      detach();
    };

    const confirmVector = () => {
      if (settled) return;
      settled = true;
      setTier("vector");
      detach();
    };

    const onSourceData = (e: MapSourceDataEvent) => {
      if (e.isSourceLoaded && e.sourceId && e.dataType === "source") confirmVector();
    };

    const onError = (e: ErrorEvent) => {
      console.error("[basemap] maplibre error on vector style", e.error);
      revertToEsri("map error event");
    };

    const watchdog = window.setTimeout(() => revertToEsri("no tile confirmed within 6s"), UPGRADE_WATCHDOG_MS);

    function detach() {
      window.clearTimeout(watchdog);
      map?.off("sourcedata", onSourceData);
      map?.off("error", onError);
    }

    map.on("sourcedata", onSourceData);
    map.on("error", onError);
    map.setStyle(OPENFREEMAP_DARK_STYLE);

    // Effect teardown (StrictMode's dev-mode mount/cleanup/remount, or a real unmount) must not
    // abandon a not-yet-settled attempt: leaving the vector style applied with the watchdog and
    // listeners gone means nothing will ever confirm or revert it, and `attempted` staying true would
    // permanently skip setup on the surviving remount, leaving `tier` stuck reporting "esri" forever
    // while the underlying map silently kept (or lost) the vector style. Resetting `attempted` here
    // lets a genuine remount retry cleanly; `revertToEsri` is a no-op via `settled` if this attempt
    // already confirmed or reverted on its own, so a real unmount after a successful upgrade doesn't
    // undo it.
    return () => {
      attempted.current = false;
      revertToEsri("effect torn down before the upgrade settled");
    };
  }, [map, enabled]);

  return tier;
}
