"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { LumenMark } from "@/components/ui/LumenMark";
import { InstallPrompt } from "./InstallPrompt";
import { Card } from "./ui/Card";
import { PersonaCard } from "./PersonaCard";
import { apiClient } from "@/lib/api/client";
import { createDemoProfile, type DemoPersonaId } from "@/lib/citizen/createDemoProfile";
import { activateProfile } from "@/lib/citizen/activateProfile";
import { EV_MODELS } from "@/lib/citizen/evModels";
import type { Language } from "@/lib/citizen/profile";

const LANGUAGES: { code: Language; label: string }[] = [
  { code: "en", label: "EN" },
  { code: "et", label: "ET" },
  { code: "ru", label: "RU" },
  { code: "uk", label: "UK" },
];

const EvIcon = (
  <path d="M4 16h1.5a2 2 0 0 0 4 0h5a2 2 0 0 0 4 0H20v-4l-2-4H7L4 12v4Z" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" />
);
const SunIcon = (
  <>
    <circle cx="12" cy="12" r="3.5" fill="none" stroke="currentColor" strokeWidth={1.8} />
    <path d="M12 3v2.5M12 18.5V21M4.2 4.2l1.8 1.8M18 18l1.8 1.8M3 12h2.5M18.5 12H21M4.2 19.8 6 18M18 6l1.8-1.8" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" />
  </>
);
const HouseIcon = (
  <path d="M4 11.5 12 4l8 7.5M6 10v9h12v-9" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" />
);
const DepotBusIcon = (
  <path d="M4 17h1a2 2 0 0 0 4 0h6a2 2 0 0 0 4 0h1V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v11Z M4 12h16" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" />
);

function evLabel(modelId: string | null): string {
  if (!modelId) return "";
  const model = EV_MODELS.find((m) => m.id === modelId);
  return model ? `${model.make} ${model.model} · ${model.batteryKwh} kWh` : "";
}

/** `/citizen/start` per persona-chooser.png. The board's four rows stay as the demo-shortcut
 * section; the addendum's real onboarding flow is offered above them as the primary path. */
export function PersonaChooser() {
  const router = useRouter();
  const [language, setLanguage] = useState<Language>("en");
  const [loadingPersona, setLoadingPersona] = useState<DemoPersonaId | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [consentChecked, setConsentChecked] = useState(false);

  async function loadDemoPersona(personaId: DemoPersonaId) {
    if (!consentChecked) {
      setLoadError("Please agree to the storage note below before loading a profile.");
      return;
    }
    setLoadError(null);
    setLoadingPersona(personaId);
    try {
      const { data, error } = await apiClient.GET("/consumers/{persona}", { params: { path: { persona: personaId } } });
      if (error || !data) throw new Error("persona fetch failed");
      const profile = { ...createDemoProfile(personaId, data), language };
      await activateProfile(profile);
      router.push("/citizen/home");
    } catch {
      setLoadError("Couldn't load that demo profile — check the API is running and try again.");
      setLoadingPersona(null);
    }
  }

  return (
    <main className="mx-auto flex w-full max-w-md flex-1 flex-col gap-5 px-5 pb-10 pt-8">
      <div className="flex items-center gap-2">
        <LumenMark size={28} ink="#1d1a17" accent="#0f6e8c" />
        <span className="text-lg font-semibold">Lumen</span>
      </div>

      <div>
        <h1 className="text-[26px] font-bold leading-tight text-citizen-ink">Set up your Lumen account</h1>
        <p className="mt-1.5 text-[14.5px] text-citizen-ink/65">
          About a minute. Demo account, no password — your profile is stored on this phone and mirrored to the
          Lumen demo server. Delete it any time from Settings.
        </p>
      </div>
      <button
        type="button"
        onClick={() => router.push("/citizen/onboarding")}
        className="rounded-2xl bg-citizen-accent px-5 py-4 text-left text-white shadow-sm"
      >
        <span className="block text-[16px] font-semibold">Start onboarding →</span>
        <span className="block text-[13px] text-white/80">Profile, home energy, EV, V2G consent</span>
      </button>

      <div className="mt-2 h-px bg-[#eee7db]" />

      <div>
        <h2 className="text-[15px] font-semibold text-citizen-ink/80">Or try Lumen as someone in Tallinn</h2>
        <p className="mt-1 text-[13px] text-citizen-ink/55">Demo profiles with synthetic data. Prices and weather are real.</p>
      </div>

      <label className="flex items-start gap-2 text-[12.5px] text-citizen-ink/70">
        <input
          type="checkbox"
          checked={consentChecked}
          onChange={(e) => setConsentChecked(e.target.checked)}
          className="mt-0.5 h-4 w-4 accent-[var(--citizen-accent)]"
        />
        <span>I agree that this profile is stored on this phone and mirrored to the Lumen demo server.</span>
      </label>

      {loadError && (
        <Card tone="warn" className="text-[13.5px] text-citizen-ink/80">
          {loadError}
        </Card>
      )}

      <div className="flex flex-col gap-3">
        <PersonaCard
          icon={EvIcon}
          title="EV owner"
          detail={`Marek, Lasnamäe · ${evLabel("hyundai-ioniq-5")} · V2G at home`}
          tag="Rotation group — resolved on load"
          href="/citizen/home"
          onSelect={(e) => {
            e.preventDefault();
            void loadDemoPersona("ev_owner_lasnamae");
          }}
        />
        <PersonaCard
          icon={SunIcon}
          title="Prosumer"
          detail="Liisa, Pirita · 6 kWp PV + Tesla-free home"
          tag="Exports to the grid"
          href="/citizen/home"
          onSelect={(e) => {
            e.preventDefault();
            void loadDemoPersona("prosumer_pirita");
          }}
        />
        <PersonaCard
          icon={HouseIcon}
          title="Resident"
          detail="Kadri, Kesklinn · 3-room flat"
          tag="Everyday household"
          href="/citizen/home"
          onSelect={(e) => {
            e.preventDefault();
            void loadDemoPersona("family_kesklinn");
          }}
        />
        <PersonaCard
          icon={DepotBusIcon}
          title="Fleet manager"
          detail="TLT Peterburi tee depot · buses · vans"
          tag="Opens the depot view"
          href="/depot"
        />
      </div>

      {loadingPersona && <p className="text-center text-[13px] text-citizen-ink/50">Loading {loadingPersona.replace(/_/g, " ")}…</p>}

      <div className="mt-2 flex items-center justify-between">
        <span className="text-[13px] text-citizen-ink/55">Language</span>
        <div className="flex gap-2">
          {LANGUAGES.map((l) => (
            <button
              key={l.code}
              type="button"
              onClick={() => setLanguage(l.code)}
              className={`h-8 rounded-full px-3 text-[12px] font-medium ${
                language === l.code ? "bg-citizen-ink text-white" : "border border-[#e7e1d6] text-citizen-ink/70"
              }`}
            >
              {l.label}
            </button>
          ))}
        </div>
      </div>

      <InstallPrompt />

      <p className="mt-6 text-center text-[12px] text-citizen-ink/40">Demo build · synthetic profiles · Tallinn</p>
    </main>
  );
}
