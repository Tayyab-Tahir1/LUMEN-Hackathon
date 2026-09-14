import { describe, expect, it } from "vitest";
import { playbackReducer, initialPlaybackState, type PlaybackState } from "./playbackReducer";

const base: PlaybackState = { ...initialPlaybackState, maxTick: 287 };

describe("playbackReducer", () => {
  it("play/pause/toggle flip the playing flag", () => {
    expect(playbackReducer(base, { type: "play" }).playing).toBe(true);
    expect(playbackReducer({ ...base, playing: true }, { type: "pause" }).playing).toBe(false);
    expect(playbackReducer(base, { type: "toggle" }).playing).toBe(true);
    expect(playbackReducer({ ...base, playing: true }, { type: "toggle" }).playing).toBe(false);
  });

  it("setSpeed replaces the speed", () => {
    expect(playbackReducer(base, { type: "setSpeed", speed: 16 }).speed).toBe(16);
  });

  it("seek clamps into [0, maxTick]", () => {
    expect(playbackReducer(base, { type: "seek", tick: 32 }).tick).toBe(32);
    expect(playbackReducer(base, { type: "seek", tick: -5 }).tick).toBe(0);
    expect(playbackReducer(base, { type: "seek", tick: 999 }).tick).toBe(287);
  });

  it("advance moves the tick and stops playback at the end of the run", () => {
    const playing = { ...base, playing: true, tick: 285 };
    const mid = playbackReducer(playing, { type: "advance", toTick: 286 });
    expect(mid).toEqual({ ...playing, tick: 286, playing: true });

    const atEnd = playbackReducer(playing, { type: "advance", toTick: 287 });
    expect(atEnd.tick).toBe(287);
    expect(atEnd.playing).toBe(false);
  });

  it("setMaxTick clamps the current tick down if it now exceeds the new max", () => {
    const seeked = playbackReducer(base, { type: "seek", tick: 200 });
    const shortened = playbackReducer(seeked, { type: "setMaxTick", maxTick: 50 });
    expect(shortened.tick).toBe(50);
    expect(shortened.maxTick).toBe(50);
  });
});
