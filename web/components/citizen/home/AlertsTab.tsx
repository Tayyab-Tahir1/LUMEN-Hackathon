import { Card } from "../ui/Card";

interface AlertRow {
  alert_id: string;
  text: string;
  channel: string;
  segment: string;
  created_at: string;
}

interface AlertsTabProps {
  alerts: AlertRow[];
}

/** "Alerts" tab = the inbox (docs/briefs/S8-lumen-web.md item 6): every console-published alert
 * matching this profile's segments, newest first. Takes the already-filtered list `useCitizenHome`
 * computes (same one `CrisisHome`'s inline alerts list uses) rather than re-querying/re-filtering,
 * so everyday and crisis mode never disagree about which alerts apply to this resident. */
export function AlertsTab({ alerts }: AlertsTabProps) {
  if (alerts.length === 0) {
    return <p className="px-5 text-[13px] text-citizen-ink/50">No alerts yet.</p>;
  }

  return (
    <div className="flex flex-col gap-2 px-5 pb-6">
      {alerts.map((alert) => (
        <Card key={alert.alert_id} className="text-[13px] text-citizen-ink/80">
          <div className="flex items-center justify-between text-[10.5px] uppercase tracking-wide text-citizen-ink/40">
            <span>{alert.channel}</span>
            <span className="font-mono-tabular">{new Date(alert.created_at).toLocaleString()}</span>
          </div>
          <p className="mt-1 leading-snug">{alert.text}</p>
        </Card>
      ))}
    </div>
  );
}
