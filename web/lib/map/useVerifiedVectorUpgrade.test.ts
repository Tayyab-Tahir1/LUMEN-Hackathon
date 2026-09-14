import { describe, expect, it, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";
import { useVerifiedVectorUpgrade } from "./useVerifiedVectorUpgrade";
import { ESRI_DARK_GRAY_STYLE, OPENFREEMAP_DARK_STYLE } from "./basemap";
import type { Map as MaplibreMapInstance } from "maplibre-gl";

/** Minimal duck-typed stand-in for maplibre's `Map` — the hook only ever calls `on`/`off`/`setStyle`. */
function fakeMap() {
  const handlers = new Map<string, Set<(e: unknown) => void>>();
  return {
    on: vi.fn((event: string, handler: (e: unknown) => void) => {
      (handlers.get(event) ?? handlers.set(event, new Set()).get(event)!).add(handler);
    }),
    off: vi.fn((event: string, handler: (e: unknown) => void) => {
      handlers.get(event)?.delete(handler);
    }),
    setStyle: vi.fn(),
    emit(event: string, payload: unknown) {
      for (const h of handlers.get(event) ?? []) h(payload);
    },
  };
}

describe("useVerifiedVectorUpgrade", () => {
  it("resets `attempted` on teardown so a superseded mount (StrictMode's dev double-invoke) doesn't permanently skip setup on the surviving remount", () => {
    const map = fakeMap();

    // First mount (React StrictMode invokes setup, then immediately tears it down before it settles).
    const first = renderHook(() => useVerifiedVectorUpgrade(map as unknown as MaplibreMapInstance, true));
    expect(map.setStyle).toHaveBeenLastCalledWith(OPENFREEMAP_DARK_STYLE);
    first.unmount(); // torn down before any sourcedata/error ever fired — never settled

    // The teardown must have actively reverted the abandoned vector style, not left it dangling.
    expect(map.setStyle).toHaveBeenCalledTimes(2);
    expect(map.setStyle).toHaveBeenLastCalledWith(ESRI_DARK_GRAY_STYLE);

    // Second, surviving mount — with the S5 final-round bug, `attempted.current` would still be `true`
    // from the first mount, so this render's effect would bail immediately: no new listeners, `tier`
    // stuck reporting "esri" forever regardless of what the map actually does.
    const second = renderHook(() => useVerifiedVectorUpgrade(map as unknown as MaplibreMapInstance, true));
    expect(map.setStyle).toHaveBeenCalledTimes(3);
    expect(map.setStyle).toHaveBeenLastCalledWith(OPENFREEMAP_DARK_STYLE); // setup ran again

    expect(second.result.current).toBe("esri"); // until a real tile-loaded signal confirms it
    act(() => map.emit("sourcedata", { isSourceLoaded: true, sourceId: "vector", dataType: "source" }));
    expect(second.result.current).toBe("vector");
  });
});
