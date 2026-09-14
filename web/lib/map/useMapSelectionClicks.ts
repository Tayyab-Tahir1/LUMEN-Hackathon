import { useCallback, useState } from "react";
import type { Map as MaplibreMapInstance } from "maplibre-gl";
import type { components } from "@/lib/api/types";
import type { Selection } from "@/lib/console/selection";
import { TALLINN_ZOOM } from "./basemap";

type Cell = components["schemas"]["Cell"];
type Site = components["schemas"]["Site"];

/** A second click on the same object within this window is a double-click ("zoom to object" per
 * docs/design/README.md's interaction model) rather than a second, redundant selection. Tracked via
 * `useState`'s functional updater (not `useRef`) so the check-and-clear happens in one atomic step
 * without a stale closure across renders, and without a ref being read from a callback stored during
 * render (react-hooks/refs) — deck.gl's picking layer sits between the cursor and maplibre's own
 * double-click-zoom handler and can swallow it on a pickable object, hence handling it ourselves. */
const DOUBLE_CLICK_MS = 350;
const DOUBLE_CLICK_ZOOM_DELTA = 2.5;

export function useMapSelectionClicks(
  mapInstance: MaplibreMapInstance | null,
  onSelect: (selection: Selection | null) => void,
  cellsById: Map<string, Cell>,
  sitesById: Map<string, Site>,
) {
  const [, setLastClickToken] = useState<{ key: string; time: number } | null>(null);

  const handlePossibleDoubleClick = useCallback(
    (key: string, lon: number, lat: number) => {
      let isDoubleClick = false;
      setLastClickToken((last) => {
        const now = Date.now();
        if (last && last.key === key && now - last.time < DOUBLE_CLICK_MS) {
          isDoubleClick = true;
          return null;
        }
        return { key, time: now };
      });
      if (isDoubleClick) {
        mapInstance?.flyTo({ center: [lon, lat], zoom: (mapInstance.getZoom() ?? TALLINN_ZOOM) + DOUBLE_CLICK_ZOOM_DELTA, duration: 600 });
      }
      return isDoubleClick;
    },
    [mapInstance],
  );

  const selectCell = useCallback(
    (cellId: string) => {
      const cell = cellsById.get(cellId);
      if (cell) handlePossibleDoubleClick(`cell:${cellId}`, cell.centroid_lon, cell.centroid_lat);
      onSelect({ kind: "cell", id: cellId });
    },
    [cellsById, handlePossibleDoubleClick, onSelect],
  );
  const selectSite = useCallback(
    (siteId: string) => {
      const site = sitesById.get(siteId);
      if (site) handlePossibleDoubleClick(`site:${siteId}`, site.lon, site.lat);
      onSelect({ kind: "site", id: siteId });
    },
    [sitesById, handlePossibleDoubleClick, onSelect],
  );
  const selectFeeder = useCallback(
    (a: string, b: string) => {
      const ca = cellsById.get(a);
      const cb = cellsById.get(b);
      if (ca && cb) handlePossibleDoubleClick(`feeder:${a}|${b}`, (ca.centroid_lon + cb.centroid_lon) / 2, (ca.centroid_lat + cb.centroid_lat) / 2);
      onSelect({ kind: "feeder", a, b });
    },
    [cellsById, handlePossibleDoubleClick, onSelect],
  );

  return { selectCell, selectSite, selectFeeder };
}
