import type { EvSessionView } from "@/lib/citizen/energyModel";
import { Card } from "../ui/Card";

interface MyEvTabProps {
  session: EvSessionView | null;
  vehicleLabel: string | null;
}

/** "My EV" tab content (docs/briefs/S8-lumen-web.md item 6): sessions, kWh, cost, savings, next
 * departure. There is exactly one live session in this data model (`ev_session` on the persona/
 * profile response) — no per-charge history exists, so "sessions" here is today's single charging
 * session, not a list; a real session-history table would need a new endpoint. */
export function MyEvTab({ session, vehicleLabel }: MyEvTabProps) {
  if (!session) {
    return <p className="px-5 text-[13px] text-citizen-ink/50">No vehicle on this profile yet.</p>;
  }

  const rows: Array<{ label: string; value: string }> = [
    { label: "Vehicle", value: vehicleLabel ?? "—" },
    { label: "Charging today", value: `${session.kwh.toFixed(1)} kWh` },
    { label: "Cost", value: `€${session.costEur.toFixed(2)}` },
    { label: "Smart-charging savings", value: `€${session.smartChargingSavingsEur.toFixed(2)}` },
    { label: "SoC now", value: `${Math.round(session.socPct)}%` },
    { label: "Next departure", value: session.nextDeparture },
  ];

  return (
    <div className="flex flex-col gap-3 px-5 pb-6">
      <Card>
        <span className="mb-2 block text-[11px] uppercase tracking-wide text-citizen-ink/45">Today&apos;s session</span>
        <dl className="flex flex-col gap-2 text-[13.5px]">
          {rows.map((row) => (
            <div key={row.label} className="flex items-center justify-between">
              <dt className="text-citizen-ink/60">{row.label}</dt>
              <dd className="font-mono-tabular font-medium text-citizen-ink">{row.value}</dd>
            </div>
          ))}
        </dl>
      </Card>
      {session.v2gCapable && (
        <Card className="text-[12.5px] text-citizen-ink/60">V2G-enrolled — your reserve floor is protected in every dispatch.</Card>
      )}
    </div>
  );
}
