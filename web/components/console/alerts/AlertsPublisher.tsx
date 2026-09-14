"use client";

import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { useAlertMutation } from "@/lib/api/queries";
import { useDraftAlertMutation } from "@/lib/api/agentQueries";
import { useOperatorLogStore } from "@/lib/store/operatorLogStore";
import { buildAlertSegment, segmentNeedsValue, type SegmentKind } from "@/lib/console/alertSegment";
import { alertDraftsFromProposal } from "@/lib/console/proposalView";

type Channel = "pwa_push" | "sms" | "cell_broadcast" | "radio";

const SEGMENT_KINDS: { id: SegmentKind; label: string }[] = [
  { id: "cell", label: "Cell" },
  { id: "group", label: "Rotation group" },
  { id: "tier", label: "Tier" },
  { id: "ev_owners", label: "EV owners" },
  { id: "vulnerable", label: "Vulnerable residents" },
];

const CHANNELS: Channel[] = ["pwa_push", "sms", "cell_broadcast", "radio"];

interface AlertsPublisherProps {
  runId: string | null;
  onClose: () => void;
}

/** Alerts publisher (docs/briefs/S6-lumen-web.md item 6): segment × channel → `POST /alerts`, with
 * the agent's multilingual draft pulled in when available (`POST /agent/alerts/draft` — needs a
 * working LLM provider behind the agent worker; falls back to manual text entry if it errors). */
export function AlertsPublisher({ runId, onClose }: AlertsPublisherProps) {
  const [kind, setKind] = useState<SegmentKind>("tier");
  const [value, setValue] = useState("T0D");
  const [channel, setChannel] = useState<Channel>("pwa_push");
  const [brief, setBrief] = useState("");
  const [text, setText] = useState("");
  const [published, setPublished] = useState<string | null>(null);
  const [draftError, setDraftError] = useState<string | null>(null);
  const [publishError, setPublishError] = useState<string | null>(null);

  const draftMutation = useDraftAlertMutation();
  const publishMutation = useAlertMutation();
  const appendLog = useOperatorLogStore((s) => s.append);

  const segment = buildAlertSegment(kind, value);
  const needsValue = segmentNeedsValue(kind);

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/50" role="dialog" aria-label="Publish alert">
      <div className="flex w-[420px] flex-col gap-3 rounded-[var(--radius-md)] border border-console-line bg-console-panel p-4 text-[11.5px]">
        <div className="flex items-center justify-between">
          <h2 className="text-[13px] font-semibold text-console-ink">Publish alert</h2>
          <button onClick={onClose} aria-label="Close" className="text-console-ink-3 hover:text-console-ink">
            ×
          </button>
        </div>

        <label className="flex flex-col gap-1">
          <span className="text-console-ink-3">Segment</span>
          <div className="flex gap-2">
            <select
              value={kind}
              onChange={(e) => setKind(e.target.value as SegmentKind)}
              className="h-[28px] rounded-[var(--radius-sm)] border border-console-line-2 bg-console-panel-2 px-2 text-console-ink"
            >
              {SEGMENT_KINDS.map((k) => (
                <option key={k.id} value={k.id}>
                  {k.label}
                </option>
              ))}
            </select>
            {needsValue && (
              <input
                value={value}
                onChange={(e) => setValue(e.target.value)}
                placeholder={kind === "tier" ? "T0D" : kind === "cell" ? "kesklinna-c11" : "1.1"}
                className="h-[28px] flex-1 rounded-[var(--radius-sm)] border border-console-line-2 bg-console-panel-2 px-2 text-console-ink"
              />
            )}
          </div>
        </label>

        <label className="flex flex-col gap-1">
          <span className="text-console-ink-3">Channel</span>
          <select
            value={channel}
            onChange={(e) => setChannel(e.target.value as Channel)}
            className="h-[28px] rounded-[var(--radius-sm)] border border-console-line-2 bg-console-panel-2 px-2 text-console-ink"
          >
            {CHANNELS.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </label>

        <label className="flex flex-col gap-1">
          <span className="text-console-ink-3">Situation brief (for the agent&rsquo;s draft)</span>
          <input
            value={brief}
            onChange={(e) => setBrief(e.target.value)}
            placeholder="e.g. cold snap, rolling outages expected tonight"
            className="h-[28px] rounded-[var(--radius-sm)] border border-console-line-2 bg-console-panel-2 px-2 text-console-ink"
          />
        </label>

        <div className="flex items-center justify-between">
          <span className="text-console-ink-3">Message</span>
          <Button
            className="h-[22px] px-2 text-[10.5px]"
            disabled={draftMutation.isPending || !runId || !brief.trim()}
            onClick={() => {
              setDraftError(null);
              draftMutation.mutate(
                { run_id: runId!, segment, languages: ["et", "en"], brief, channel },
                {
                  onSuccess: (card) => {
                    const drafts = alertDraftsFromProposal(card);
                    const combined = drafts ? Object.values(drafts).join("\n\n") : "";
                    if (combined) setText(combined);
                    else setDraftError("Agent responded but drafted no text — write it manually below.");
                  },
                  onError: () => setDraftError("Could not reach the agent (no LLM provider configured here) — write it manually below."),
                },
              );
            }}
          >
            {draftMutation.isPending ? "Drafting…" : "Get agent draft"}
          </Button>
        </div>
        {draftError && <p className="text-status-warn">{draftError}</p>}
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="Alert text (or generate a draft above)"
          className="h-24 resize-none rounded-[var(--radius-sm)] border border-console-line-2 bg-console-panel-2 p-2 text-console-ink"
        />

        {published ? (
          <p className="text-status-good">Published to {published}.</p>
        ) : (
          <>
            {publishError && <p className="text-status-serious">{publishError}</p>}
            <div className="flex gap-2">
              <Button
                disabled={!text.trim() || publishMutation.isPending}
                onClick={() => {
                  setPublishError(null);
                  publishMutation.mutate(
                    { segment, text, channel },
                    {
                      onSuccess: () => {
                        setPublished(`${segment} · ${channel}`);
                        appendLog({ runId: runId ?? "", tick: 0, kind: "alert_published", detail: `${segment} via ${channel}: ${text.slice(0, 80)}` });
                      },
                      onError: () => setPublishError("Could not publish the alert — check the connection and try again."),
                    },
                  );
                }}
              >
                Publish
              </Button>
              <Button variant="ghost" onClick={onClose}>
                Cancel
              </Button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
