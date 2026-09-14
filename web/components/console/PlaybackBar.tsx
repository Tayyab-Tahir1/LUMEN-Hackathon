import { Button } from "@/components/ui/Button";
import { SPEED_STEPS } from "@/lib/store/playbackReducer";
import { formatTickClock } from "@/lib/format";

interface PlaybackBarProps {
  playing: boolean;
  speed: number;
  tick: number;
  maxTick: number;
  onTogglePlay: () => void;
  onSpeedChange: (speed: number) => void;
  onSeek: (tick: number) => void;
}

/** Play/pause/speed/seek — drives every chart and the map from the same clock, per docs/API.md WS protocol. */
export function PlaybackBar({ playing, speed, tick, maxTick, onTogglePlay, onSpeedChange, onSeek }: PlaybackBarProps) {
  return (
    <div className="flex items-center gap-2 px-2">
      <Button onClick={onTogglePlay} aria-label={playing ? "Pause" : "Play"}>
        {playing ? "❙❙ pause" : "▷ play"}
      </Button>
      <select
        value={speed}
        onChange={(e) => onSpeedChange(Number(e.target.value))}
        aria-label="Playback speed"
        className="h-[28px] rounded-[var(--radius-sm)] border border-console-line-2 bg-console-panel-2 px-1.5 font-mono-tabular text-[11.5px] text-console-ink"
      >
        {SPEED_STEPS.map((s) => (
          <option key={s} value={s}>
            ×{s}
          </option>
        ))}
      </select>
      <input
        type="range"
        min={0}
        max={maxTick}
        value={tick}
        onChange={(e) => onSeek(Number(e.target.value))}
        aria-label="Tick scrubber"
        className="h-1 w-[160px] appearance-none rounded-full bg-console-line-2 accent-[#8ad6ea]"
      />
      <span className="font-mono-tabular text-[11.5px] text-console-ink-2">
        tick {tick} / {maxTick} · {formatTickClock(tick)}
      </span>
    </div>
  );
}
