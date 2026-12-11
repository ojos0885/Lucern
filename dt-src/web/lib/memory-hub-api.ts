import { apiFetch, apiUrl, asJsonOrThrow } from "@/lib/api";

export interface LineRowDTO {
  number?: number;
  kind: "title" | "blank" | "section" | "bullet";
  text: string;
  entry_id: string | null;
  section: string | null;
}

export interface BlindspotItem {
  tag: string;
  lapses?: number;
  source?: string;
}

export interface MemoryAuditItem {
  entry_id: string;
  key: "recent" | "scope" | "preferences" | "profile";
  text: string;
  status: "superseded_by_decay" | "superseded_by_breakthrough";
  queued: boolean;
}

export interface DismissedBlindspotItem {
  tag_key: string;
  tag: string;
  reason?: string;
  dismissed_at?: number;
}

export type LedgerName = "preferences" | "profile";

export async function memoryRequest<T>(path: string, method = "GET", body?: unknown, signal?: AbortSignal): Promise<T> {
  const response = await apiFetch(apiUrl("/api/memory/" + path), {
    method, signal,
    ...(body === undefined ? {} : { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  });
  return asJsonOrThrow(response) as Promise<T>;
}
