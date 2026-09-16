"use client";

import { EV_MODELS } from "@/lib/citizen/evModels";
import type { CitizenProfile } from "@/lib/citizen/profile";
import { Card } from "../ui/Card";
import { StepShell } from "./fields";

const HEATING_LABEL: Record<string, string> = {
  district: "District heating",
  heat_pump: "Heat pump",
  electric: "Electric heating",
  gas: "Gas",
};

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between border-b border-[#f1ece2] py-2 text-[13.5px] last:border-0">
      <span className="text-citizen-ink/55">{label}</span>
      <span className="font-medium text-citizen-ink">{value}</span>
    </div>
  );
}

/** Onboarding step e: review before "Finish" (docs/briefs/S7-lumen-web.md addendum item 8e). */
export function StepSummary({ draft }: { draft: Partial<CitizenProfile> }) {
  const vehicleModel = draft.vehicle ? EV_MODELS.find((m) => m.id === draft.vehicle!.modelId) : undefined;

  return (
    <StepShell title="Review your profile" subtitle="This is a demo account — no password, nothing sent to a real utility.">
      <Card>
        <Row label="Name" value={draft.name ?? "—"} />
        <Row label="Address" value={draft.address ?? "—"} />
        <Row label="Outage group" value={draft.outageGroup ?? "not resolved"} />
        <Row label="Household" value={`${draft.householdSize ?? "—"} people${draft.medicalDependency ? " · vulnerable" : ""}`} />
        <Row label="Home" value={`${draft.homeType ?? "—"} · ${HEATING_LABEL[draft.heating ?? ""] ?? "—"}`} />
        {draft.hasPV && <Row label="Solar" value={`${draft.pvKwp} kWp`} />}
        {draft.hasBattery && <Row label="Home battery" value={`${draft.batteryKwh} kWh`} />}
        {draft.vehicle && vehicleModel && (
          <Row label="Vehicle" value={`${vehicleModel.make} ${vehicleModel.model} · ${vehicleModel.batteryKwh} kWh`} />
        )}
        {draft.v2g?.optIn && <Row label="V2G" value={`${draft.v2g.participation} · reserve ${draft.v2g.reserveSocPct}%`} />}
      </Card>
    </StepShell>
  );
}
