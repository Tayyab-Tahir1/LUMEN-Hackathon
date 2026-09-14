export interface PlaybackState {
  playing: boolean;
  speed: number;
  tick: number;
  maxTick: number;
}

export type PlaybackAction =
  | { type: "play" }
  | { type: "pause" }
  | { type: "toggle" }
  | { type: "setSpeed"; speed: number }
  | { type: "seek"; tick: number }
  | { type: "advance"; toTick: number }
  | { type: "setMaxTick"; maxTick: number };

export const SPEED_STEPS = [1, 2, 4, 8, 16, 32] as const;

export const initialPlaybackState: PlaybackState = {
  playing: false,
  speed: 1,
  tick: 0,
  maxTick: 0,
};

function clampTick(tick: number, maxTick: number): number {
  if (tick < 0) return 0;
  if (tick > maxTick) return maxTick;
  return tick;
}

export function playbackReducer(state: PlaybackState, action: PlaybackAction): PlaybackState {
  switch (action.type) {
    case "play":
      return { ...state, playing: true };
    case "pause":
      return { ...state, playing: false };
    case "toggle":
      return { ...state, playing: !state.playing };
    case "setSpeed":
      return { ...state, speed: action.speed };
    case "seek":
      return { ...state, tick: clampTick(action.tick, state.maxTick) };
    case "advance": {
      const tick = clampTick(action.toTick, state.maxTick);
      const playing = tick >= state.maxTick ? false : state.playing;
      return { ...state, tick, playing };
    }
    case "setMaxTick":
      return { ...state, maxTick: action.maxTick, tick: clampTick(state.tick, action.maxTick) };
    default:
      return state;
  }
}
