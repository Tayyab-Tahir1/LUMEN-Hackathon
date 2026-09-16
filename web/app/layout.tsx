import type { Metadata } from "next";
import { IBM_Plex_Sans, IBM_Plex_Mono } from "next/font/google";
import "./globals.css";
import { Providers } from "./providers";

const plexSans = IBM_Plex_Sans({
  variable: "--font-sans",
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  display: "swap",
  fallback: ["-apple-system", "BlinkMacSystemFont", "Segoe UI", "sans-serif"],
});

const plexMono = IBM_Plex_Mono({
  variable: "--font-mono",
  subsets: ["latin"],
  weight: ["400", "500"],
  display: "swap",
  fallback: ["ui-monospace", "SFMono-Regular", "Menlo", "Consolas", "monospace"],
});

export const metadata: Metadata = {
  title: "Lumen — Operator console",
  description: "Blackout survivability planner and V2G island orchestrator",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    // `min-h-full`, not `h-full` (S7 fix round item 10): `height: 100%` on <html> hard-caps it at
    // the viewport, so any page taller than one viewport (any onboarding step with a few fields)
    // overflowed past <body>'s own box -- and CSS propagates <body>'s background to the canvas,
    // so the console's dark bg-console-bg bled in below the citizen light theme's own content box.
    <html lang="en" className={`${plexSans.variable} ${plexMono.variable} min-h-full antialiased`}>
      <body className="min-h-full flex flex-col bg-console-bg text-console-ink">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
