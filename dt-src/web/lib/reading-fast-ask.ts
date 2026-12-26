import { apiFetch, apiUrl } from "@/lib/api";
import { browserStorage } from "@/shared/storage";
import { activeWorkspaceId } from "@/lib/workspace-scope";
import type { NormalisedRect } from "@/lib/reading-api";

export type ReadingAskGear = "fast" | "deep";
export type FastAskSelfRating = "understood" | "confused" | null;

export interface PrereqConcept {
  id: string;
  label: string;
  question: string;
}

export interface FastAskAnchorRef {
  anchorId: string;
  materialId: string;
  locator: number;
  rects: NormalisedRect[];
  quote: string;
}

export interface FastAskTurn {
  id: string;
  question: string;
  contextExcerpt?: string;
  locator: number;
  referenceLocators?: number[];
  answer: string;
  streaming: boolean;
  prereqConcepts: PrereqConcept[];
  status: "streaming" | "ok" | "no_llm_configured" | "error";
  source?: "llm" | "prebaked_offline" | "fallback";
  analogyApplied?: boolean;
  copyablePrompt?: string;
  errorMessage?: string;
  selfRating: FastAskSelfRating;
  anchor?: FastAskAnchorRef | null;
  imageBase64?: string;
  imageMimeType?: "image/png" | "image/jpeg" | "image/webp";
  imagePreviewDataUrl?: string;
}

export interface FastAskStreamPayload {
  question: string;
  context_excerpt?: string | null;
  parent_session_id?: string | null;
  material_id?: string | null;
  search_scope?: {
    scope: "book" | "section";
    page_from?: number;
    page_to?: number;
    recent_pages?: number[];
  };
  locator?: string | number | null;
  analogy_directive?: string | null;
  image_base64?: string | null;
  image_mime_type?: "image/png" | "image/jpeg" | "image/webp";
  language: "zh" | "en";
}

export interface FastAskStreamMeta {
  locator: number | null;
  reference_locators?: number[];
  jump_anchor_id: string | null;
  mode: string;
  analogy_applied: boolean;
}

export interface FastAskStreamDone {
  answer: string;
  prereq_concepts: PrereqConcept[];
  spoiler_guarded: boolean;
  spoiler_notice: string;
  status: "ok" | "no_llm_configured" | "error";
  copyable_prompt: string;
  latency_ms: number;
  source: "llm" | "prebaked_offline" | "fallback";
  jump_anchor_id: string | null;
  core_memory_card_text: string;
}

export interface FastAskFollowUpDetail {
  question: string;
  quote?: string;
  locator?: number;
  rects?: NormalisedRect[];
  source: "text" | "snip" | "answer" | "hook";
  anchorId?: string;
  imageBase64?: string;
  imageDataUrl?: string;
  imageMimeType?: "image/png" | "image/jpeg" | "image/webp";
  forceFast?: boolean;
}

export const READER_FAST_FOLLOWUP_EVENT = "dt:reading-fast-followup";

const ASK_GEAR_STORAGE_KEY = "dt.reading.askGear.v1";
const ASK_GEAR_CHANGED_EVENT = "dt:reading-ask-gear-changed";
const SELF_RATING_STORAGE_PREFIX = "dt.reading.fastSelfRatings.v1:";

export function readReadingAskGear(): ReadingAskGear {
  const raw = browserStorage.readRaw("local", ASK_GEAR_STORAGE_KEY);
  return raw === "deep" ? "deep" : "fast";
}

export function getServerReadingAskGear(): ReadingAskGear {
  return "fast";
}

export function writeReadingAskGear(gear: ReadingAskGear): void {
  browserStorage.writeRaw("local", ASK_GEAR_STORAGE_KEY, gear);
  if (typeof window !== "undefined") {
    window.dispatchEvent(new Event(ASK_GEAR_CHANGED_EVENT));
  }
}

export function subscribeReadingAskGear(onChange: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  const onStorage = (event: StorageEvent) => {
    if (!event.key || event.key === ASK_GEAR_STORAGE_KEY) onChange();
  };
  window.addEventListener("storage", onStorage);
  window.addEventListener(ASK_GEAR_CHANGED_EVENT, onChange);
  return () => {
    window.removeEventListener("storage", onStorage);
    window.removeEventListener(ASK_GEAR_CHANGED_EVENT, onChange);
  };
}

export function readLocalSelfRatings(materialId: string): Record<string, FastAskSelfRating> {
  if (!materialId) return {};
  const raw = browserStorage.readRaw("local", `${SELF_RATING_STORAGE_PREFIX}${materialId}`);
  if (!raw) return {};
  try {
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === "object" ? (parsed as Record<string, FastAskSelfRating>) : {};
  } catch {
    return {};
  }
}

/** Local-only self-check persistence. Deliberately NEVER touches FSRS or mastery stores. */
export function writeLocalSelfRating(
  materialId: string,
  turnId: string,
  rating: FastAskSelfRating,
): void {
  if (!materialId || !turnId) return;
  const current = readLocalSelfRatings(materialId);
  if (rating === null) {
    delete current[turnId];
  } else {
    current[turnId] = rating;
  }
  const keys = Object.keys(current);
  if (keys.length > 80) {
    for (const staleKey of keys.slice(0, keys.length - 80)) {
      delete current[staleKey];
    }
  }
  browserStorage.writeRaw("local", `${SELF_RATING_STORAGE_PREFIX}${materialId}`, JSON.stringify(current));
}

export function dispatchReadingFastFollowUp(detail: FastAskFollowUpDetail): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new CustomEvent<FastAskFollowUpDetail>(READER_FAST_FOLLOWUP_EVENT, { detail }));
}

function parseSseFrame(rawFrame: string): { event: string; data: unknown } | null {
  const lines = rawFrame.split(/\r?\n/);
  let eventName = "message";
  const dataLines: string[] = [];
  for (const line of lines) {
    if (!line || line.startsWith(":")) continue;
    if (line.startsWith("event:")) {
      eventName = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      dataLines.push(line.slice(5).trim());
    }
  }
  if (!dataLines.length) return null;
  const joined = dataLines.join("\n");
  try {
    return { event: eventName, data: JSON.parse(joined) };
  } catch {
    return { event: eventName, data: { text: joined } };
  }
}

export async function streamFastAsk(
  payload: FastAskStreamPayload,
  callbacks: {
    signal?: AbortSignal;
    onMeta?: (meta: FastAskStreamMeta) => void;
    onDelta?: (text: string) => void;
    onDone?: (done: FastAskStreamDone) => void;
    onError?: (message: string, copyablePrompt?: string) => void;
  },
): Promise<void> {
  const ws = activeWorkspaceId();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    Accept: "text/event-stream",
  };
  if (ws) headers["X-Workspace-Id"] = ws;

  const boundedPayload: FastAskStreamPayload = {
    ...payload,
    question: payload.question.trim().slice(0, 1000),
    context_excerpt: payload.context_excerpt
      ? payload.context_excerpt.trim().slice(0, 3000)
      : payload.context_excerpt,
  };

  const response = await apiFetch(apiUrl("/api/chat/btw/stream"), {
    method: "POST",
    headers,
    body: JSON.stringify(boundedPayload),
    signal: callbacks.signal,
    skipAuthRedirect: true,
  });

  if (!response.ok) {
    throw new Error(`Fast-ask stream failed (${response.status})`);
  }

  const reader = response.body?.getReader();
  if (!reader) {
    throw new Error("Streaming response body is unavailable");
  }

  const decoder = new TextDecoder("utf-8");
  let buffer = "";
  let receivedDone = false;

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const parts = buffer.split(/\r?\n\r?\n/);
      buffer = parts.pop() ?? "";
      for (const part of parts) {
        const parsed = parseSseFrame(part);
        if (!parsed) continue;
        const data = parsed.data as Record<string, unknown>;
        if (parsed.event === "meta") {
          callbacks.onMeta?.(data as unknown as FastAskStreamMeta);
        } else if (parsed.event === "delta") {
          const chunk = typeof data.text === "string" ? data.text : "";
          if (chunk) callbacks.onDelta?.(chunk);
        } else if (parsed.event === "done") {
          receivedDone = true;
          callbacks.onDone?.(data as unknown as FastAskStreamDone);
        } else if (parsed.event === "error") {
          receivedDone = true;
          callbacks.onError?.(
            typeof data.message === "string" ? data.message : "Stream error",
            typeof data.copyable_prompt === "string" ? data.copyable_prompt : undefined,
          );
        }
      }
    }
    buffer += decoder.decode(new Uint8Array(), { stream: false });
    if (buffer.trim()) {
      const parsed = parseSseFrame(buffer);
      if (parsed) {
        const data = parsed.data as Record<string, unknown>;
        if (parsed.event === "meta") {
          callbacks.onMeta?.(data as unknown as FastAskStreamMeta);
        } else if (parsed.event === "done") {
          receivedDone = true;
          callbacks.onDone?.(data as unknown as FastAskStreamDone);
        } else if (parsed.event === "delta") {
          if (typeof data.text === "string" && data.text) callbacks.onDelta?.(data.text);
        } else if (parsed.event === "error") {
          receivedDone = true;
          callbacks.onError?.(
            typeof data.message === "string" ? data.message : "Stream error",
            typeof data.copyable_prompt === "string" ? data.copyable_prompt : undefined,
          );
        }
      }
    }
    if (!receivedDone && !callbacks.signal?.aborted) {
      callbacks.onDone?.({
        answer: "",
        prereq_concepts: [],
        spoiler_guarded: false,
        spoiler_notice: "",
        status: "ok",
        copyable_prompt: "",
        latency_ms: 0,
        source: "llm",
        jump_anchor_id: null,
        core_memory_card_text: "",
      });
    }
  } finally {
    try {
      reader.releaseLock();
    } catch {
      // Stream already released or closed.
    }
  }
}
