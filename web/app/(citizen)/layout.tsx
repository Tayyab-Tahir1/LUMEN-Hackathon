import { ServiceWorkerRegister } from "@/components/citizen/ServiceWorkerRegister";

/** Citizen theme (light, warm) overrides the console-dark `<body>` default for every route in
 * this group (docs/design/README.md: citizen surfaces are C_BG/C_INK, never console colours). */
export default function CitizenLayout({ children }: { children: React.ReactNode }) {
  // `flex-1` alone, no explicit `min-h-*` (S7 fix round item 10): an explicit percentage/length
  // `min-height` on a flex item disables the browser's automatic content-based minimum size for
  // that item, which is what let this div's own box stay pinned to exactly one viewport tall even
  // though its child content (any onboarding step with more than a few fields) needed more --
  // the console's dark <body> background then showed through below that point. `flex-1` in
  // <body>'s flex column already makes this div fill the viewport when content is short; dropping
  // the explicit min-height lets it grow past the viewport when content is tall.
  return (
    <div className="flex flex-1 flex-col bg-citizen-bg text-citizen-ink" style={{ fontSize: "var(--text-citizen-body)" }}>
      <ServiceWorkerRegister />
      {children}
    </div>
  );
}
