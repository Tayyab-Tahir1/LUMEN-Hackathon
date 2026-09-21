import { create } from "zustand";
import { createRingBuffer, pushTick, getTick, latestTick, type TickRingBuffer, type TickRecord } from "./ringBuffer";
import { playbackReducer, initialPlaybackState, type PlaybackState, type PlaybackAction } from "./playbackReducer";

const RING_CAPACITY = 320; // scenario horizons run up to 288 ticks (72h @ 15min)

export type ConnectionStatus = "idle" | "connecting" | "open" | "closed" | "error";

interface RunStoreState {
  runId: string | null;
  scenarioId: string | null;
  controllerName: string | null;
  /** Which committed city pack the current run belongs to (S8 pilot-fix follow-up: "city picker" is
   * now in scope, per the supervisor -- see docs/briefs/S8-lumen-web.md's follow-up). Mirrors
   * `scenarioId`/`controllerName` above: the console page's own `useUrlParam("city", ...)` state is
   * what actually drives the picker and the city/weather/DER queries immediately on selection; this
   * store copy is "the city the active run was created against", set alongside the run the same way
   * `scenarioId`/`controllerName` already are, for any consumer that only has `useRunStore` in
   * scope and no city prop threaded to it. */
  cityId: string | null;
  connectionStatus: ConnectionStatus;
  buffer: TickRingBuffer;
  playback: PlaybackState;
  /** False right after a manual scrub — new ticks stop moving the playhead until the user presses
   * play again, or the playhead is (re)seeked to the latest buffered tick. See S5 fix brief item 4. */
  followLive: boolean;

  setRun: (params: { runId: string; scenarioId: string; controllerName: string; cityId: string; nTicks: number }) => void;
  setConnectionStatus: (status: ConnectionStatus) => void;
  ingestTick: (record: TickRecord) => void;
  dispatchPlayback: (action: PlaybackAction) => void;
  reset: () => void;
}

export const useRunStore = create<RunStoreState>((set) => ({
  runId: null,
  scenarioId: null,
  controllerName: null,
  cityId: null,
  connectionStatus: "idle",
  buffer: createRingBuffer(RING_CAPACITY),
  playback: initialPlaybackState,
  followLive: true,

  setRun: ({ runId, scenarioId, controllerName, cityId, nTicks }) =>
    set({
      runId,
      scenarioId,
      controllerName,
      cityId,
      buffer: createRingBuffer(RING_CAPACITY),
      playback: playbackReducer(initialPlaybackState, { type: "setMaxTick", maxTick: Math.max(0, nTicks - 1) }),
      followLive: true,
    }),

  setConnectionStatus: (status) => set({ connectionStatus: status }),

  // The playhead only follows the live stream while both playing AND followLive — a manual scrub
  // (see dispatchPlayback below) drops followLive so a new tick arriving doesn't yank the playhead
  // back to "now" out from under the operator reviewing an earlier tick.
  ingestTick: (record) =>
    set((state) => ({
      buffer: pushTick(state.buffer, record),
      playback:
        state.playback.playing && state.followLive
          ? playbackReducer(state.playback, { type: "advance", toTick: record.tick })
          : state.playback,
    })),

  dispatchPlayback: (action) =>
    set((state) => {
      const playback = playbackReducer(state.playback, action);
      let followLive = state.followLive;
      if (action.type === "seek") {
        const latest = latestTick(state.buffer);
        followLive = latest === undefined || playback.tick >= latest;
      } else if (action.type === "play" || (action.type === "toggle" && !state.playback.playing)) {
        followLive = true;
      }
      return { playback, followLive };
    }),

  reset: () =>
    set({
      runId: null,
      scenarioId: null,
      controllerName: null,
      cityId: null,
      connectionStatus: "idle",
      buffer: createRingBuffer(RING_CAPACITY),
      playback: initialPlaybackState,
      followLive: true,
    }),
}));

export function selectCurrentTick(state: RunStoreState): TickRecord | undefined {
  return getTick(state.buffer, state.playback.tick);
}
