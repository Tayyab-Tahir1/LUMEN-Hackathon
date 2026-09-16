import { CRISIS_TARIFF_EUR_PER_KWH, type EvSessionView } from "@/lib/citizen/energyModel";
import { EnergyRing } from "../ui/EnergyRing";
import { Card } from "../ui/Card";

interface CrisisEnergyCardProps {
  session: EvSessionView;
  reserveSocPct: number;
  dischargeKw: number;
  hoursSupported: number;
}

/** "Your EV is helping" card in crisis mode (citizen-crisis.png): discharging kW, kWh delivered,
 * hours of essential load kept up, and the crisis-tariff earnings. */
export function CrisisEnergyCard({ session, reserveSocPct, dischargeKw, hoursSupported }: CrisisEnergyCardProps) {
  const reserveFrac = reserveSocPct / 100;
  const dischargedFrac = Math.max(0, (session.socPct - reserveSocPct) / 100) * 0.5;
  const availableFrac = Math.max(0, 1 - reserveFrac - dischargedFrac);
  const earnedEur = session.kwh * CRISIS_TARIFF_EUR_PER_KWH;

  return (
    <Card className="flex items-center gap-4">
      <EnergyRing
        centerValue={`${Math.round(session.socPct)}%`}
        centerLabel="SoC now"
        segments={[
          { key: "discharged", fraction: dischargedFrac, color: "#186f8c" },
          { key: "available", fraction: availableFrac, color: "#8ad6ea" },
          { key: "reserve", fraction: reserveFrac, color: "#c9622a" },
        ]}
      />
      <div className="min-w-0 flex-1 text-[13.5px]">
        <p className="text-[11px] uppercase tracking-wide text-citizen-ink/45">Your EV is helping</p>
        <p className="mt-0.5 font-semibold text-citizen-ink">Discharging {dischargeKw.toFixed(0)} kW</p>
        <p className="mt-1.5 text-citizen-ink/75">
          {session.kwh.toFixed(0)} kWh delivered. Your car kept essential loads running for{" "}
          <span className="font-semibold text-citizen-ink">{hoursSupported.toFixed(1)} h</span>. Reserve untouched.
        </p>
        <p className="mt-1.5 font-semibold text-citizen-accent">+€{earnedEur.toFixed(2)} earned</p>
      </div>
    </Card>
  );
}
