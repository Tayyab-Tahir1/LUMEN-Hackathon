"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const ICONS: Record<string, React.ReactNode> = {
  Home: (
    <path d="M4 11.5 12 4l8 7.5M6 10v9h12v-9" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" />
  ),
  "My EV": (
    <path
      d="M4 16h1.5a2 2 0 0 0 4 0h5a2 2 0 0 0 4 0H20v-4l-2-4H7L4 12v4Z"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  ),
  Outages: (
    <path d="M13 2 4 14h6l-1 8 9-12h-6l1-8Z" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinejoin="round" />
  ),
  Alerts: (
    <path
      d="M12 3a5 5 0 0 0-5 5v3.5L5 15h14l-2-3.5V8a5 5 0 0 0-5-5ZM10 18a2 2 0 0 0 4 0"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  ),
};

const TABS: { label: string; href: string }[] = [
  { label: "Home", href: "/citizen/home" },
  { label: "My EV", href: "/citizen/home#ev" },
  { label: "Outages", href: "/citizen/home#outages" },
  { label: "Alerts", href: "/citizen/home#alerts" },
];

/** Bottom tab bar on every resident home screen (citizen-everyday.png / citizen-crisis.png).
 * "My EV"/"Outages"/"Alerts" scroll the current home page to that section's `id` (S7 fix round
 * item 19 -- the previous `?tab=` query params were read by nothing, so these tabs went nowhere).
 * A section only exists when it's relevant (e.g. "Outages" has no target in everyday mode, since
 * there's nothing to show) -- following the link then behaves like "Home". */
export function BottomNav() {
  const pathname = usePathname();
  return (
    <nav className="sticky bottom-0 z-10 flex h-16 items-stretch justify-around border-t border-[#eee7db] bg-white px-2">
      {TABS.map((tab) => {
        const active = tab.label === "Home" && pathname === "/citizen/home";
        return (
          <Link
            key={tab.label}
            href={tab.href}
            aria-label={tab.label}
            aria-current={active ? "page" : undefined}
            className={`flex flex-1 flex-col items-center justify-center gap-1 text-[11px] font-medium ${active ? "text-citizen-accent" : "text-citizen-ink/45"}`}
          >
            <svg width={22} height={22} viewBox="0 0 24 24" aria-hidden>
              {ICONS[tab.label]}
            </svg>
            {tab.label}
          </Link>
        );
      })}
    </nav>
  );
}
