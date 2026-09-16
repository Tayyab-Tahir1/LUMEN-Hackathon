"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import type { RiskState } from "@/lib/colors";
import { StatusPill } from "../ui/StatusPill";

interface StatusHeaderProps {
  name: string;
  district: string;
  riskState: RiskState;
  crisisOverride: boolean;
  /** Overrides the pill's default label for `riskState` (S7 fix round item 18's "can't reach
   * Lumen" state, or the demo crisis toggle's "Emergency (demo)"). */
  statusLabel?: string;
  onToggleCrisis: () => void;
}

function greetingForHour(hour: number): string {
  if (hour < 5) return "Good night";
  if (hour < 12) return "Good morning";
  if (hour < 18) return "Good afternoon";
  return "Good evening";
}

/** Greeting header shared by everyday and crisis modes (citizen-everyday.png / citizen-crisis.png).
 * `new Date()` is read once after mount, not during render (S7 fix round item 15): a value read
 * during render can differ between the server-rendered HTML and the client's first paint, which
 * React flags as a hydration mismatch. The greeting also now reflects the real hour instead of
 * always saying "Good morning" at 9pm. */
export function StatusHeader({ name, district, riskState, crisisOverride, statusLabel, onToggleCrisis }: StatusHeaderProps) {
  const [now, setNow] = useState<Date | null>(null);
  // `Date.now()` must not run during SSR (server time != client time, and this value drives visible
  // text) -- there's no "derive during render" alternative for a client-only value read once on mount.
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => setNow(new Date()), []);

  const greeting = now ? greetingForHour(now.getHours()) : "Hello";
  const today = now ? now.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" }) : "";

  return (
    <div className="flex items-start justify-between px-5 pt-6">
      <div>
        <h1 className="text-[24px] font-bold leading-tight text-citizen-ink">{greeting}, {name}</h1>
        <p className="mt-0.5 text-[13.5px] text-citizen-ink/55">
          Tallinn · {district}{today ? ` · ${today}` : ""}
        </p>
      </div>
      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={onToggleCrisis}
          title="Toggle crisis mode (demo)"
          aria-label="Toggle crisis mode (demo)"
          aria-pressed={crisisOverride}
        >
          <StatusPill state={riskState} label={statusLabel} />
        </button>
        <Link href="/citizen/settings" aria-label="Settings" title="Settings" className="text-citizen-ink/45">
          <svg width={20} height={20} viewBox="0 0 24 24" aria-hidden>
            <path
              d="M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6Zm8.5-3a7.9 7.9 0 0 0-.14-1.5l1.9-1.48-1.9-3.3-2.24.9a8 8 0 0 0-2.6-1.5L15 2h-3.8l-.52 2.4-.02.12a8 8 0 0 0-2.6 1.5l-2.24-.9-1.9 3.3 1.9 1.48A8 8 0 0 0 5.5 12a8 8 0 0 0 .14 1.5l-1.9 1.48 1.9 3.3 2.24-.9a8 8 0 0 0 2.6 1.5l.52 2.4H15l.5-2.4a8 8 0 0 0 2.6-1.5l2.24.9 1.9-3.3-1.9-1.48c.1-.49.14-.99.14-1.5Z"
              fill="none"
              stroke="currentColor"
              strokeWidth={1.6}
              strokeLinejoin="round"
            />
          </svg>
        </Link>
      </div>
    </div>
  );
}
