"use client";

import { useEffect, useState } from "react";

interface BeforeInstallPromptEvent extends Event {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
}

/** Install prompt on `/citizen/start` (docs/briefs/S7-lumen-web.md item 6). Chromium fires
 * `beforeinstallprompt` only when the manifest + service worker are both registered — this
 * component just captures that event and offers a manual "Install Lumen" button instead of the
 * browser's own (easy to miss) mini-infobar; Safari/iOS never fire it, so the button simply never
 * appears there and the app still installs via the native "Add to Home Screen" share action. */
export function InstallPrompt() {
  const [deferred, setDeferred] = useState<BeforeInstallPromptEvent | null>(null);
  const [installed, setInstalled] = useState(false);

  useEffect(() => {
    function onPrompt(e: Event) {
      e.preventDefault();
      setDeferred(e as BeforeInstallPromptEvent);
    }
    function onInstalled() {
      setInstalled(true);
      setDeferred(null);
    }
    window.addEventListener("beforeinstallprompt", onPrompt);
    window.addEventListener("appinstalled", onInstalled);
    return () => {
      window.removeEventListener("beforeinstallprompt", onPrompt);
      window.removeEventListener("appinstalled", onInstalled);
    };
  }, []);

  if (!deferred || installed) return null;

  return (
    <button
      type="button"
      onClick={async () => {
        await deferred.prompt();
        await deferred.userChoice;
        setDeferred(null);
      }}
      className="flex items-center justify-center gap-2 rounded-2xl border border-[#e7e1d6] bg-white py-3 text-[14px] font-medium text-citizen-ink"
    >
      Install Lumen on this phone
    </button>
  );
}
