"use client";

import { useState } from "react";
import { useAskCitizenAgentMutation } from "@/lib/api/citizenQueries";
import { Card } from "../ui/Card";

interface CitizenAssistantProps {
  runId: string | null;
  cellId: string;
}

/** Citizen assistant box (citizen-crisis.png), backed by `POST /agent/citizen`
 * (docs/AGENT.md — answers grounded in Lumen state only). Needs a live `runId`; without one it
 * shows the same offline-answer copy the API itself returns when it can't ground a reply. */
export function CitizenAssistant({ runId, cellId }: CitizenAssistantProps) {
  const [question, setQuestion] = useState("");
  const ask = useAskCitizenAgentMutation();

  function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!runId || question.trim() === "") return;
    ask.mutate({ run_id: runId, cell_id: cellId, question: question.trim() });
  }

  return (
    <Card>
      <p className="text-[13px] font-semibold text-citizen-ink">Ask Lumen</p>
      <form onSubmit={submit} className="mt-2 flex gap-2">
        <input
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="When will my power come back?"
          disabled={!runId}
          className="h-11 flex-1 rounded-xl border border-[#e7e1d6] bg-white px-3 text-[14px] outline-none focus:border-citizen-accent disabled:opacity-50"
        />
        <button type="submit" disabled={!runId || ask.isPending} className="h-11 rounded-xl bg-citizen-accent px-4 text-[13px] font-semibold text-white disabled:opacity-40">
          Ask
        </button>
      </form>
      {!runId && <p className="mt-2 text-[12px] text-citizen-ink/45">Not connected to a live run — offline answer only.</p>}
      {ask.isError && (
        <p className="mt-2 text-[12px] font-medium text-citizen-accent-2">Couldn&rsquo;t reach Lumen — try again in a moment.</p>
      )}
      {ask.data && (
        <div className="mt-3 rounded-xl bg-[#faf7f2] p-3 text-[13.5px] text-citizen-ink/80">
          {!ask.data.grounded && <p className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-citizen-accent-2">Offline answer</p>}
          <p>{ask.data.answer}</p>
        </div>
      )}
    </Card>
  );
}
