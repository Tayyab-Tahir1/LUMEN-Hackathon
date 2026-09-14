"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "./client";

/** Lumen Agent endpoints (`lumen-s6-agent`, shipped live during S6 — see docs/API.md's sibling brief
 * docs/briefs/S6-lumen-agent.md). Typed against the real, generated OpenAPI client like every other
 * query in this file; no mock fallback layer — see docs/PROGRESS.md's S6 entry for why (the agent
 * needs a working LLM provider to actually produce proposals, which this demo environment's env
 * doesn't have wired up, so an empty list here is a true "no proposals yet", not a client bug). */

export function useAgentProposalsQuery(runId: string | null) {
  return useQuery({
    queryKey: ["agent-proposals", runId],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/runs/{run_id}/agent/proposals", { params: { path: { run_id: runId! } } });
      if (error) throw error;
      return data;
    },
    enabled: Boolean(runId),
    refetchInterval: 5000,
  });
}

export function useDecideProposalMutation(runId: string | null) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ proposalId, decision, note }: { proposalId: string; decision: "approved" | "rejected"; note?: string }) => {
      const { data, error } = await apiClient.POST("/runs/{run_id}/agent/proposals", {
        params: { path: { run_id: runId! } },
        body: { proposal_id: proposalId, decision, note },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["agent-proposals", runId] });
      queryClient.invalidateQueries({ queryKey: ["agent-audit", runId] });
    },
  });
}

export function useAgentAuditQuery(runId: string | null) {
  return useQuery({
    queryKey: ["agent-audit", runId],
    queryFn: async () => {
      const { data, error } = await apiClient.GET("/runs/{run_id}/agent/audit", { params: { path: { run_id: runId! } } });
      if (error) throw error;
      return data;
    },
    enabled: Boolean(runId),
    refetchInterval: 5000,
  });
}

/** No read endpoint exists for the agent's own paused/resumed state (`AgentRuntime.is_paused` is
 * never exposed over REST) — the caller tracks the optimistic toggle client-side (see ConsolePage's
 * `agentPaused` state) rather than polling for a value the API can't return. */
export function usePauseAgentMutation(runId: string | null) {
  return useMutation({
    mutationFn: async (paused: boolean) => {
      const { error } = await apiClient.POST("/runs/{run_id}/agent/pause", {
        params: { path: { run_id: runId! }, query: { resume: !paused } },
      });
      if (error) throw error;
    },
  });
}

export function useDraftAlertMutation() {
  return useMutation({
    mutationFn: async (body: { run_id: string; segment: string; languages: string[]; brief: string; channel: string }) => {
      const { data, error } = await apiClient.POST("/agent/alerts/draft", { body });
      if (error) throw error;
      return data;
    },
  });
}
