"use client";

import { useMemo } from "react";
import { CRISIS_TARIFF_EUR_PER_KWH } from "@/lib/citizen/energyModel";
import { EV_MODELS } from "@/lib/citizen/evModels";
import type { CitizenProfile, ContactPreference, NotificationPermission, ProfileFieldErrors, V2GParticipation } from "@/lib/citizen/profile";
import { Card } from "../ui/Card";
import { SegmentedField, StepShell, ToggleField } from "./fields";

const PARTICIPATION: { value: V2GParticipation; label: string }[] = [
  { value: "home_only", label: "Home only" },
  { value: "crisis_only", label: "Crisis only" },
  { value: "always", label: "Always" },
];

const NOTIFICATIONS: { value: NotificationPermission; label: string }[] = [
  { value: "push", label: "Push notifications" },
  { value: "in_app", label: "In-app only" },
];

const CONTACT_PREFERENCES: { value: ContactPreference; label: string }[] = [
  { value: "push", label: "Push" },
  { value: "sms", label: "SMS" },
  { value: "call", label: "Phone call" },
];

interface StepV2GProps {
  draft: Partial<CitizenProfile>;
  errors: ProfileFieldErrors;
  update: (patch: Partial<CitizenProfile>) => void;
}

/** Onboarding step d (docs/briefs/S7-lumen-web.md addendum item 8d) — skipped entirely by the
 * wizard for a household with no vehicle, or a vehicle that can't discharge (see OnboardingWizard's
 * step list). */
export function StepV2G({ draft, errors, update }: StepV2GProps) {
  const model = useMemo(() => EV_MODELS.find((m) => m.id === draft.vehicle?.modelId), [draft.vehicle]);
  const v2g = draft.v2g ?? {
    participation: "home_only" as V2GParticipation,
    reserveSocPct: 40,
    optIn: false,
    notification: "in_app" as NotificationPermission,
    contactPreference: "push" as ContactPreference,
  };

  function setV2g(patch: Partial<NonNullable<CitizenProfile["v2g"]>>) {
    update({ v2g: { ...v2g, ...patch } });
  }

  return (
    <StepShell title="Let your car help the city" subtitle={`Your ${model?.make ?? ""} ${model?.model ?? "EV"} can feed power back during a crisis.`}>
      <SegmentedField
        label="Participation"
        value={v2g.participation}
        onChange={(val) => setV2g({ participation: val as V2GParticipation })}
        options={PARTICIPATION}
      />
      <label className="block">
        <span className="mb-1.5 flex items-center justify-between text-[13px] font-medium text-citizen-ink/75">
          <span>Reserve state of charge</span>
          <span className="font-mono-tabular">{v2g.reserveSocPct}%</span>
        </span>
        <input
          type="range"
          min={10}
          max={80}
          value={v2g.reserveSocPct}
          onChange={(e) => setV2g({ reserveSocPct: Number(e.target.value) })}
          className="w-full accent-[var(--citizen-accent)]"
        />
        <span className="mt-1 block text-[12px] text-citizen-ink/45">Lumen never discharges your car below this — your own trips come first.</span>
        {errors.v2gReserveSocPct && <span className="mt-1 block text-[12px] font-medium text-citizen-accent-2">{errors.v2gReserveSocPct}</span>}
      </label>
      <Card className="text-[13.5px] text-citizen-ink/75">
        <p className="font-semibold text-citizen-ink">Compensation</p>
        <p className="mt-1">
          Standby: €2.50/month · Crisis discharge: €{CRISIS_TARIFF_EUR_PER_KWH.toFixed(2)}/kWh · Degradation
          compensation included.
        </p>
      </Card>
      <SegmentedField
        label="Notifications"
        value={v2g.notification}
        onChange={(val) => setV2g({ notification: val as NotificationPermission })}
        options={NOTIFICATIONS}
      />
      <SegmentedField
        label="Contact preference for V2G events"
        value={v2g.contactPreference}
        onChange={(val) => setV2g({ contactPreference: val as ContactPreference })}
        options={CONTACT_PREFERENCES}
      />
      <ToggleField
        label="I consent to Lumen discharging my EV within these limits"
        checked={v2g.optIn}
        onChange={(v) => setV2g({ optIn: v })}
      />
    </StepShell>
  );
}
