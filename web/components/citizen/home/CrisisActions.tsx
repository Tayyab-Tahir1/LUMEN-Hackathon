"use client";

import { useEffect, useState } from "react";
import { useCreateCheckinMutation } from "@/lib/api/citizenQueries";
import { drainQueue, enqueueCheckin, peekQueue, type QueuedCheckin } from "@/lib/citizen/checkinQueue";
import type { CitizenProfile } from "@/lib/citizen/profile";
import { BigButton } from "../ui/BigButton";

const CheckIcon = <path d="M4 12l5 5L20 6" fill="none" stroke="currentColor" strokeWidth={2.2} strokeLinecap="round" strokeLinejoin="round" />;
const WarnIcon = <path d="M12 3 2 20h20L12 3Zm0 6v5m0 3h.01" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" />;
const BoltIcon = <path d="M13 2 4 14h6l-1 8 9-12h-6l1-8Z" fill="none" stroke="currentColor" strokeWidth={2} strokeLinejoin="round" />;
const EvIcon = (
  <path d="M4 16h1.5a2 2 0 0 0 4 0h5a2 2 0 0 0 4 0H20v-4l-2-4H7L4 12v4Z" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" />
);

interface CrisisActionsProps {
  profile: CitizenProfile;
  hubId?: string | null;
  carKwh?: number | null;
}

/** Two-way crisis actions (citizen-crisis.png): I'm okay / I need help / report outage / volunteer
 * my EV — each a check-in (`POST /citizen/checkins`) that lands on the console's Welfare tab. */
export function CrisisActions({ profile, hubId, carKwh }: CrisisActionsProps) {
  const checkin = useCreateCheckinMutation();
  const [sent, setSent] = useState<string | null>(null);
  const [queuedCount, setQueuedCount] = useState(0);

  // Replay whatever's queued once we're back online, or on first mount if already online (S7 fix
  // round item 7). A renewed failure re-queues rather than dropping the check-in.
  useEffect(() => {
    // localStorage is unavailable during SSR, so this can only ever run after mount -- there is no
    // "derive during render" alternative for a client-only source read once on mount.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setQueuedCount(peekQueue().length);
    async function replay() {
      const queued = drainQueue();
      for (const item of queued) {
        try {
          await checkin.mutateAsync(item);
        } catch {
          enqueueCheckin(item);
        }
      }
      setQueuedCount(peekQueue().length);
    }
    if (navigator.onLine) void replay();
    window.addEventListener("online", replay);
    return () => window.removeEventListener("online", replay);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `checkin.mutateAsync` is stable enough for this one-shot replay-on-online effect
  }, []);

  function send(kind: "ok" | "need_help" | "outage" | "volunteer_ev") {
    const payload: QueuedCheckin = {
      profile_id: profile.id,
      profileToken: profile.profileToken,
      cell_id: profile.cellId,
      kind,
      hub_id: kind === "volunteer_ev" ? hubId : undefined,
      car_kwh: kind === "volunteer_ev" ? carKwh : undefined,
    };
    checkin.mutate(payload, {
      onSuccess: () => setSent(kind),
      onError: () => {
        enqueueCheckin(payload);
        setQueuedCount(peekQueue().length);
      },
    });
  }

  return (
    <div className="flex flex-col gap-3">
      {sent && <p className="text-center text-[13px] font-medium text-citizen-accent">Sent — thank you.</p>}
      {checkin.isError && (
        <p className="text-center text-[13px] font-medium text-citizen-accent-2">
          Couldn&rsquo;t reach Lumen — saved, will send automatically when you&rsquo;re back online.
        </p>
      )}
      {queuedCount > 0 && (
        <p className="text-center text-[12px] text-citizen-ink/55">
          {queuedCount} check-in{queuedCount > 1 ? "s" : ""} queued for when you&rsquo;re back online.
        </p>
      )}
      <div className="flex gap-3">
        <BigButton variant="primary" icon={CheckIcon} onClick={() => send("ok")} disabled={checkin.isPending}>
          I&rsquo;m okay
        </BigButton>
        <BigButton variant="danger" icon={WarnIcon} onClick={() => send("need_help")} disabled={checkin.isPending}>
          I need help
        </BigButton>
      </div>
      <div className="flex gap-3">
        <BigButton variant="outline" icon={BoltIcon} onClick={() => send("outage")} disabled={checkin.isPending}>
          Report outage
        </BigButton>
        <BigButton variant="outline" icon={EvIcon} onClick={() => send("volunteer_ev")} disabled={checkin.isPending || !profile.vehicle}>
          Volunteer EV
        </BigButton>
      </div>
    </div>
  );
}
