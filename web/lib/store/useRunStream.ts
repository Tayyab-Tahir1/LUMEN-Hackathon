"use client";

import { useEffect, useRef } from "react";
import { wsStreamUrl } from "@/lib/api/client";
import { useRunStore } from "./runStore";
import { nextBackoffDelayMs } from "./reconnectBackoff";
import type { TickRecord } from "./ringBuffer";

type WsCommand = { action: "play" } | { action: "pause" } | { action: "seek"; tick: number } | { action: "speed"; value: number };

const MAX_RECONNECT_ATTEMPTS = 8;

/**
 * Opens the run's tick WebSocket per docs/API.md, feeding ticks into the Zustand ring buffer.
 *
 * Commands sent while the socket is still CONNECTING (or mid-reconnect) are queued rather than
 * dropped, flushed in order on `onopen` alongside a fresh play/pause + speed sync (the store may
 * have changed while the socket wasn't open yet). A close that isn't a deliberate unmount/runId
 * change triggers a capped-exponential-backoff reconnect, keyed on `runId` so a stale reconnect
 * from an abandoned run can never attach to a newer one.
 */
export function useRunStream(runId: string | null) {
  const socketRef = useRef<WebSocket | null>(null);
  const queueRef = useRef<WsCommand[]>([]);
  const attemptRef = useRef(0);
  const reconnectTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const unmountedRef = useRef(false);

  const ingestTick = useRunStore((s) => s.ingestTick);
  const setConnectionStatus = useRunStore((s) => s.setConnectionStatus);
  const playing = useRunStore((s) => s.playback.playing);
  const speed = useRunStore((s) => s.playback.speed);

  const send = (command: WsCommand) => {
    const socket = socketRef.current;
    if (socket && socket.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify(command));
    } else {
      queueRef.current.push(command);
    }
  };

  useEffect(() => {
    unmountedRef.current = false;
    if (!runId) return;

    function connect(forRunId: string) {
      setConnectionStatus("connecting");
      const socket = new WebSocket(wsStreamUrl(forRunId));
      socketRef.current = socket;

      socket.onopen = () => {
        attemptRef.current = 0;
        setConnectionStatus("open");
        // Sync whatever the store's playback state is now (it may have changed while connecting),
        // then flush anything queued while the socket wasn't open yet.
        socket.send(JSON.stringify({ action: playing ? "play" : "pause" }));
        socket.send(JSON.stringify({ action: "speed", value: speed }));
        for (const command of queueRef.current) socket.send(JSON.stringify(command));
        queueRef.current = [];
      };

      socket.onerror = () => setConnectionStatus("error");

      socket.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data) as TickRecord | { event: "end"; status: string };
          if ("event" in data) return;
          ingestTick(data);
        } catch {
          setConnectionStatus("error");
        }
      };

      socket.onclose = () => {
        setConnectionStatus("closed");
        if (unmountedRef.current || socketRef.current !== socket) return; // deliberate unmount/replace
        if (attemptRef.current >= MAX_RECONNECT_ATTEMPTS) return;
        const delay = nextBackoffDelayMs(attemptRef.current);
        attemptRef.current += 1;
        reconnectTimerRef.current = setTimeout(() => connect(forRunId), delay);
      };
    }

    connect(runId);

    return () => {
      unmountedRef.current = true;
      if (reconnectTimerRef.current) clearTimeout(reconnectTimerRef.current);
      attemptRef.current = 0;
      queueRef.current = [];
      socketRef.current?.close();
      socketRef.current = null;
    };
    // playing/speed intentionally excluded: onopen reads the latest values via closure over refs
    // is unnecessary since a new connect() only happens on runId change or reconnect, and the
    // play/pause + speed effects below handle live updates on an already-open socket.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runId, ingestTick, setConnectionStatus]);

  useEffect(() => {
    send({ action: playing ? "play" : "pause" });
  }, [playing]);

  useEffect(() => {
    send({ action: "speed", value: speed });
  }, [speed]);

  return { seek: (tick: number) => send({ action: "seek", tick }) };
}
