"use client";

import { useMemo, useState } from "react";
import { Tabs } from "@/components/ui/Tabs";
import { PlaybackBar } from "./PlaybackBar";
import { EventLogTable } from "./EventLogTable";
import { IslandsTable } from "./IslandsTable";
import { islandsTableFromTick, eventLogFromTicks } from "@/lib/console/islandsAndEvents";
import type { PlaybackState } from "@/lib/store/playbackReducer";
import type { TickRecord } from "@/lib/store/ringBuffer";

const EMERGENCY_TABS = ["Event log", "Islands", "Dispatch", "Power flow", "Feeders · pandapower", "Actions", "Agent audit"];
const NORMAL_TABS = ["Readiness checklist", "Watchlist", "Smart charging", "Elering live", "Weather", "Agent audit"];

interface BottomTabsProps {
  mode: "emergency" | "normal";
  playback: PlaybackState;
  tick: TickRecord | undefined;
  bufferedTicks: TickRecord[];
  onTogglePlay: () => void;
  onSpeedChange: (speed: number) => void;
  onSeek: (tick: number) => void;
}

/** Event log and Islands render real tick data (S5 scope); the rest stay shells for S6. */
export function BottomTabs({ mode, playback, tick, bufferedTicks, onTogglePlay, onSpeedChange, onSeek }: BottomTabsProps) {
  const tabs = mode === "emergency" ? EMERGENCY_TABS : NORMAL_TABS;
  const [active, setActive] = useState(tabs[0]);
  const activeTab = tabs.includes(active) ? active : tabs[0];

  const islandRows = useMemo(() => islandsTableFromTick(tick), [tick]);
  const eventRows = useMemo(() => eventLogFromTicks(bufferedTicks), [bufferedTicks]);

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <Tabs
        tabs={tabs}
        active={activeTab}
        onChange={setActive}
        trailing={
          <PlaybackBar
            playing={playback.playing}
            speed={playback.speed}
            tick={playback.tick}
            maxTick={playback.maxTick}
            onTogglePlay={onTogglePlay}
            onSpeedChange={onSpeedChange}
            onSeek={onSeek}
          />
        }
      />
      <div className="min-h-0 flex-1 overflow-auto">
        {activeTab === "Event log" ? (
          <EventLogTable rows={eventRows} />
        ) : activeTab === "Islands" ? (
          <IslandsTable rows={islandRows} />
        ) : (
          <p className="p-3 text-[11.5px] text-console-ink-3">Coming in S6 — {activeTab}.</p>
        )}
      </div>
    </div>
  );
}
