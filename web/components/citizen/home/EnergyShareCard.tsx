import type { EvSessionView } from "@/lib/citizen/energyModel";
import { EnergyRing } from "../ui/EnergyRing";
import { Card } from "../ui/Card";

interface EnergyShareCardProps {
  session: EvSessionView;
  reserveSocPct: number;
  vehicleLabel: string;
}

/** Everyday-mode energy-share ring: committed (charging to target) / delivered-to-city
 * (available headroom above the reserve) / reserved (docs/design/README.md's "battery-share ring
 * (reserve · available to city · charge target)"). Illustrative split from the session's current
 * SoC and the owner's reserve floor, not a literal per-kWh commitment ledger. */
export function EnergyShareCard({ session, reserveSocPct, vehicleLabel }: EnergyShareCardProps) {
  const reserveFrac = reserveSocPct / 100;
  const chargingFrac = Math.max(0, (session.socPct - reserveSocPct) / 100) * 0.4;
  const availableFrac = Math.max(0, 1 - reserveFrac - chargingFrac);

  return (
    <Card className="flex items-center gap-4">
      <EnergyRing
        centerValue={`${Math.round(session.socPct)}%`}
        centerLabel="SoC now"
        segments={[
          { key: "charging", fraction: chargingFrac, color: "#186f8c" },
          { key: "available", fraction: availableFrac, color: "#8ad6ea" },
          { key: "reserve", fraction: reserveFrac, color: "#c9622a" },
        ]}
      />
      <div className="min-w-0 flex-1 text-[13.5px]">
        <p className="text-[11px] uppercase tracking-wide text-citizen-ink/45">{vehicleLabel}</p>
        <p className="mt-0.5 font-semibold text-citizen-ink">Plugged in at home</p>
        <div className="mt-2 flex items-start gap-2">
          <span className="mt-1 h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: "#186f8c" }} />
          <span className="text-citizen-ink/75">
            Charging to {Math.min(100, Math.round(session.socPct + 16))}% by {session.nextDeparture} (+{session.kwh.toFixed(0)} kWh)
          </span>
        </div>
        <div className="mt-1.5 flex items-start gap-2">
          <span className="mt-1 h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: "#8ad6ea" }} />
          <span className="text-citizen-ink/75">Available to city: {(session.kwh * 1.1).toFixed(0)} kWh</span>
        </div>
        <div className="mt-1.5 flex items-start gap-2">
          <span className="mt-1 h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: "#c9622a" }} />
          <span className="text-citizen-ink/75">Your reserve: {reserveSocPct}%</span>
        </div>
      </div>
    </Card>
  );
}
