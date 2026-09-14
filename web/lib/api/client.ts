import createClient from "openapi-fetch";
import type { paths } from "./types";

export const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export const apiClient = createClient<paths>({ baseUrl: API_BASE_URL });

export function wsStreamUrl(runId: string): string {
  const wsBase = API_BASE_URL.replace(/^http/, "ws");
  return `${wsBase}/runs/${runId}/stream`;
}
