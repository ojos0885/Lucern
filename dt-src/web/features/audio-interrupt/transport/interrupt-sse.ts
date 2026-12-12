import { apiFetch, apiUrl } from "@/shared/api/client";

export type InterruptPedagogyMode =
  | "direct_qa"
  | "zero_base_explain"
  | "socratic_hint";

export interface InlineSegmentFallbackPayload {
  title?: string;
  segment_text?: string;
  prev_text?: string;
  next_text?: string;
  source_title?: string;
  material_id?: string | null;
  locator?: number | null;
  voice_degraded?: boolean;
  voice_engine?: string;
}

export interface InterruptQaPayload {
  question: string;
  segment_index: number;
  current_time_ms: number;
  language: "zh" | "en";
  pedagogy_mode?: InterruptPedagogyMode;
  inline_segment_fallback?: InlineSegmentFallbackPayload | null;
}

export interface InterruptTextDeltaEvent {
  delta: string;
}

export interface InterruptSentenceReadyEvent {
  sentence_idx: number;
  display_text: string;
  spoken_text: string;
}

export interface InterruptAudioChunkEvent {
  sentence_idx: number;
  audio_base64: string;
  mime_type: string;
  tts_tier_used: string;
  voice_degraded: boolean;
  speed?: number;
}

export interface InterruptCitationRef {
  source_id?: string;
  title?: string;
  page_or_timestamp?: string;
  locator_href?: string;
  quote?: string;
  material_id?: string | null;
}

export interface InterruptDoneEvent {
  citations: InterruptCitationRef[];
  voice_degraded: boolean;
  tts_tier_used: string;
  resume_hint_ms: number;
}

export interface InterruptSseHandlers {
  onTextDelta?: (ev: InterruptTextDeltaEvent) => void;
  onSentenceReady?: (ev: InterruptSentenceReadyEvent) => void;
  onAudioChunk?: (ev: InterruptAudioChunkEvent) => void;
  onDone?: (ev: InterruptDoneEvent) => void;
}

function dispatchSseBlock(rawBlock: string, handlers: InterruptSseHandlers): boolean {
  const lines = rawBlock.split(/\r?\n/);
  let eventName = "message";
  const dataLines: string[] = [];

  for (const line of lines) {
    if (!line || line.startsWith(":")) continue;
    if (line.startsWith("event:")) {
      eventName = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      dataLines.push(line.slice(5).trimStart());
    }
  }

  if (dataLines.length === 0) return false;
  const rawData = dataLines.join("\n");
  let parsed: unknown;
  try {
    parsed = JSON.parse(rawData);
  } catch {
    return false;
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return false;

  if (eventName === "text_delta") {
    handlers.onTextDelta?.(parsed as InterruptTextDeltaEvent);
  } else if (eventName === "sentence_ready") {
    handlers.onSentenceReady?.(parsed as InterruptSentenceReadyEvent);
  } else if (eventName === "audio_chunk") {
    handlers.onAudioChunk?.(parsed as InterruptAudioChunkEvent);
  } else if (eventName === "done") {
    const done = parsed as InterruptDoneEvent;
    if (
      !Array.isArray(done.citations) ||
      typeof done.voice_degraded !== "boolean" ||
      typeof done.tts_tier_used !== "string" ||
      !Number.isFinite(done.resume_hint_ms)
    ) return false;
    handlers.onDone?.(done);
    return true;
  }
  return false;
}

export async function streamAudioInterruptQa(
  episodeId: string,
  payload: InterruptQaPayload,
  handlers: InterruptSseHandlers,
  signal?: AbortSignal,
): Promise<void> {
  const safeId = encodeURIComponent(episodeId || "brief");
  const resp = await apiFetch(
    apiUrl(`/api/audio-overview/episodes/${safeId}/interrupt-qa`),
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "text/event-stream",
      },
      body: JSON.stringify(payload),
      signal,
      timeoutMs: 0,
    },
  );

  if (!resp.ok) {
    let detail = `${resp.status} ${resp.statusText}`;
    try {
      const body = (await resp.json()) as { detail?: unknown };
      if (typeof body?.detail === "string" && body.detail.trim()) {
        detail = body.detail;
      }
    } catch {
      /* ignore non-JSON error body */
    }
    throw new Error(detail);
  }

  let receivedDone = false;
  let buffer = "";
  function consume(chunk: string) {
    buffer += chunk;
    const blocks = buffer.split(/\r?\n\r?\n/);
    // Only a blank line ends a frame. At EOF even valid JSON in the tail
    // might be an incomplete event and must not acknowledge the question.
    buffer = blocks.pop() ?? "";
    for (const block of blocks) {
      if (receivedDone || signal?.aborted) break;
      receivedDone = dispatchSseBlock(block, handlers);
    }
  }

  if (!resp.body) {
    consume(await resp.text());
  } else {
    const reader = resp.body.getReader();
    const decoder = new TextDecoder();
    const cancel = () => { void reader.cancel().catch(() => {}); };
    signal?.addEventListener("abort", cancel, { once: true });
    try {
      while (!receivedDone && !signal?.aborted) {
        const { value, done } = await reader.read();
        if (done) break;
        consume(decoder.decode(value, { stream: true }));
      }
    } finally {
      signal?.removeEventListener("abort", cancel);
      if (receivedDone || signal?.aborted) cancel();
      reader.releaseLock();
    }
  }
  if (!receivedDone && !signal?.aborted) {
    throw new Error("Podcast answer ended before the done event.");
  }
}
