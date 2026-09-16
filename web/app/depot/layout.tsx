/** `/depot` uses the console's dark theme (depot.png/depot-vehicle.png), not the citizen light
 * theme — the fleet-manager persona is an operator surface, not a resident one. */
export default function DepotLayout({ children }: { children: React.ReactNode }) {
  return <div className="flex min-h-full flex-1 flex-col bg-console-bg text-console-ink">{children}</div>;
}
