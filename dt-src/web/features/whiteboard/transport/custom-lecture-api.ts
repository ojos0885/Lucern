import { apiFetch, apiUrl } from "@/lib/api";
import { activeWorkspaceId } from "@/lib/workspace-scope";
import type {
  WhiteboardLessonDeck,
  WhiteboardLessonFrame,
} from "./whiteboard-api";

export type CustomLectureSourceKind =
  | "photo_problem"
  | "wrong_question"
  | "pdf_excerpt"
  | "free_question";

export type CustomLecturePaceMode = "fast_45s" | "standard" | "socratic";

export type CustomLectureLanguage = "zh" | "en";

export type VerificationMode =
  | "sympy_verified"
  | "conceptual"
  | "unverified_timeout"
  | "unverified_error";

export type SolverDomain =
  | "calculus"
  | "algebra"
  | "linear_algebra"
  | "physics_mechanics"
  | "physics_circuit"
  | "chemistry_stoichiometry"
  | "arithmetic"
  | "conceptual";

export interface PdfContextInput {
  material_id?: string;
  page_number?: number | null;
  excerpt_text?: string;
  quote_locator?: string;
  title?: string;
  page_anchors?: number[];
}

export interface CustomLectureRequest {
  source_kind: CustomLectureSourceKind;
  question_text?: string;
  image_description?: string;
  wrong_question_id?: string | null;
  pdf_context?: PdfContextInput | null;
  subject_hint?: string;
  pace_mode?: CustomLecturePaceMode;
  language?: CustomLectureLanguage;
  data_saver_mode?: boolean;
}

export interface VerifiedFactCoordinate {
  x: number;
  y: number;
  label: string;
}

export interface VerifiedFactSheet {
  sympy_verified: boolean;
  verification_mode: VerificationMode;
  solver_domain: SolverDomain;
  expressions: string[];
  computed_values: Record<string, unknown>;
  key_coordinates: VerifiedFactCoordinate[];
  verification_summary: string;
  sandbox_mode?: string;
  elapsed_ms?: number;
}

export interface PdfAnchorSpec {
  material_id: string;
  page_number: number;
  excerpt_text: string;
  quote_locator: string;
  title: string;
  frame_page_map: Record<string, number>;
}

export interface ClosureSeedSpec {
  wrong_question_capture_ready: boolean;
  wrong_question_id?: string | null;
  capture_title: string;
  capture_summary: string;
  isomorphic_variant_seed: Record<string, unknown>;
}

export interface CustomLectureMeta {
  source_kind: CustomLectureSourceKind;
  pace_mode: CustomLecturePaceMode;
  language: CustomLectureLanguage;
  data_saver_mode: boolean;
  reasoning_effort_applied: string;
  degraded: boolean;
  degraded_reason?: string | null;
  verified_facts: VerifiedFactSheet;
  pdf_anchor?: PdfAnchorSpec | null;
  closure_seed: ClosureSeedSpec;
}

export interface CustomLectureResponse extends WhiteboardLessonDeck {
  custom_meta: CustomLectureMeta;
}

export interface CustomLectureDegradedEvent {
  reason: string;
  preserved_verified_facts: boolean;
  sympy_verified?: boolean;
  message: string;
}

export interface CustomLectureFrameReadyEvent {
  frame_index: number;
  total_frames: number;
  is_first_frame: boolean;
  frame: WhiteboardLessonFrame;
}

export type CustomLectureErrorKind =
  | "rate_limited_429"
  | "timeout"
  | "network"
  | "server";

export class CustomLectureApiError extends Error {
  readonly kind: CustomLectureErrorKind;
  readonly status?: number;
  readonly retryAfterSec?: number;

  constructor(
    message: string,
    opts: {
      kind: CustomLectureErrorKind;
      status?: number;
      retryAfterSec?: number;
    },
  ) {
    super(message);
    this.name = "CustomLectureApiError";
    this.kind = opts.kind;
    this.status = opts.status;
    this.retryAfterSec = opts.retryAfterSec;
  }
}

export interface CustomLectureRequestOptions {
  workspaceId?: string;
  signal?: AbortSignal;
  timeoutMs?: number;
}

export interface CustomLectureStreamCallbacks {
  signal?: AbortSignal;
  workspaceId?: string;
  timeoutMs?: number;
  onVerifiedFacts?: (facts: VerifiedFactSheet) => void;
  onDegraded?: (event: CustomLectureDegradedEvent) => void;
  onFrameReady?: (event: CustomLectureFrameReadyEvent) => void;
  onDone?: (lecture: CustomLectureResponse) => void;
}

const DEFAULT_CUSTOM_LECTURE_TIMEOUT_MS = 65_000;
const CUSTOM_LECTURE_SYNC_PATH = "/api/whiteboard/custom-lecture";
const CUSTOM_LECTURE_STREAM_PATH = "/api/whiteboard/custom-lecture/stream";

export function classifyCustomLectureError(err: unknown): {
  kind: CustomLectureErrorKind;
  status?: number;
} {
  if (err instanceof CustomLectureApiError) {
    return { kind: err.kind, status: err.status };
  }
  if (err && typeof err === "object") {
    const maybeStatus = (err as { status?: unknown }).status;
    if (typeof maybeStatus === "number") {
      if (maybeStatus === 429) return { kind: "rate_limited_429", status: 429 };
      if (maybeStatus === 408 || maybeStatus === 504) {
        return { kind: "timeout", status: maybeStatus };
      }
      if (maybeStatus >= 500) return { kind: "server", status: maybeStatus };
    }
    const name = String((err as { name?: unknown }).name ?? "").toLowerCase();
    const msg = String((err as { message?: unknown }).message ?? "").toLowerCase();
    if (
      msg.includes("429") ||
      msg.includes("rate limit") ||
      msg.includes("too many requests")
    ) {
      return { kind: "rate_limited_429", status: 429 };
    }
    if (name.includes("timeout") || msg.includes("timeout") || msg.includes("timed out")) {
      return { kind: "timeout" };
    }
    if (
      name === "typeerror" ||
      msg.includes("failed to fetch") ||
      msg.includes("network") ||
      msg.includes("load failed")
    ) {
      return { kind: "network" };
    }
  }
  return { kind: "network" };
}

function buildHeaders(
  accept: string,
  workspaceId?: string,
): Record<string, string> {
  const ws = workspaceId ?? activeWorkspaceId();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    Accept: accept,
  };
  if (ws) headers["X-Workspace-Id"] = ws;
  return headers;
}

function createTimedSignal(
  externalSignal: AbortSignal | undefined,
  timeoutMs: number,
): { signal: AbortSignal; didTimeout: () => boolean; cleanup: () => void } {
  const controller = new AbortController();
  let timedOut = false;

  const onExternalAbort = () => {
    controller.abort(externalSignal?.reason);
  };
  if (externalSignal) {
    if (externalSignal.aborted) {
      controller.abort(externalSignal.reason);
    } else {
      externalSignal.addEventListener("abort", onExternalAbort, { once: true });
    }
  }

  const timer =
    timeoutMs > 0
      ? globalThis.setTimeout(() => {
          timedOut = true;
          controller.abort(new Error("Custom lecture request timed out"));
        }, timeoutMs)
      : null;

  return {
    signal: controller.signal,
    didTimeout: () => timedOut,
    cleanup: () => {
      if (timer !== null) globalThis.clearTimeout(timer);
      externalSignal?.removeEventListener("abort", onExternalAbort);
    },
  };
}

function toHttpApiError(response: Response): CustomLectureApiError {
  const retryRaw = response.headers.get("retry-after");
  const retryAfterSec =
    retryRaw && /^\d+$/.test(retryRaw.trim()) ? Number(retryRaw.trim()) : undefined;
  if (response.status === 429) {
    return new CustomLectureApiError(`Rate limited (${response.status})`, {
      kind: "rate_limited_429",
      status: 429,
      retryAfterSec,
    });
  }
  if (response.status === 408 || response.status === 504) {
    return new CustomLectureApiError(`Request timed out (${response.status})`, {
      kind: "timeout",
      status: response.status,
    });
  }
  return new CustomLectureApiError(`Custom lecture request failed (${response.status})`, {
    kind: "server",
    status: response.status,
  });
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
    return { event: eventName, data: { message: joined } };
  }
}

function formatFastApiDetail(detail: unknown, fallback: string): string {
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const msgs = detail
      .map((item) =>
        item && typeof item === "object" && "msg" in item
          ? String((item as { msg?: unknown }).msg ?? "")
          : "",
      )
      .filter(Boolean);
    if (msgs.length > 0) return msgs.join("; ");
  }
  return fallback;
}

export async function postLectureClosureRequest<TResponse>(
  payload: Record<string, unknown>,
  signal?: AbortSignal,
): Promise<TResponse> {
  const response = await apiFetch(apiUrl("/api/whiteboard/lecture-closure"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
    skipAuthRedirect: true,
  });
  if (!response.ok) {
    let reason = `HTTP ${response.status}`;
    try {
      const errBody = (await response.json()) as { detail?: unknown };
      reason = formatFastApiDetail(errBody?.detail, reason);
    } catch {
      // keep HTTP status reason
    }
    throw new Error(reason);
  }
  return (await response.json()) as TResponse;
}

export async function postNumericCurveRequest<TResponse>(
  payload: unknown,
  signal?: AbortSignal,
): Promise<TResponse> {
  const response = await apiFetch(apiUrl("/api/lab/numeric-curve"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
    skipAuthRedirect: true,
  });
  if (!response.ok) {
    let reason = `HTTP ${response.status}`;
    try {
      const errBody = (await response.json()) as { detail?: unknown };
      reason = formatFastApiDetail(errBody?.detail, reason);
    } catch {
      // keep HTTP status reason
    }
    throw new Error(reason);
  }
  return (await response.json()) as TResponse;
}

export async function compileCustomLecture(
  payload: CustomLectureRequest,
  options?: CustomLectureRequestOptions,
): Promise<CustomLectureResponse> {
  const timeoutMs = options?.timeoutMs ?? DEFAULT_CUSTOM_LECTURE_TIMEOUT_MS;
  const { signal, didTimeout, cleanup } = createTimedSignal(options?.signal, timeoutMs);
  try {
    const response = await apiFetch(apiUrl(CUSTOM_LECTURE_SYNC_PATH), {
      method: "POST",
      headers: buildHeaders("application/json", options?.workspaceId),
      body: JSON.stringify(payload),
      signal,
      skipAuthRedirect: true,
    });
    if (!response.ok) {
      throw toHttpApiError(response);
    }
    return (await response.json()) as CustomLectureResponse;
  } catch (err) {
    if (didTimeout()) {
      throw new CustomLectureApiError("Custom lecture compilation timed out", {
        kind: "timeout",
      });
    }
    if (err instanceof CustomLectureApiError) throw err;
    if (options?.signal?.aborted) throw err;
    const classified = classifyCustomLectureError(err);
    throw new CustomLectureApiError(
      err instanceof Error ? err.message : "Network error",
      classified,
    );
  } finally {
    cleanup();
  }
}

export async function streamCustomLecture(
  payload: CustomLectureRequest,
  callbacks: CustomLectureStreamCallbacks = {},
): Promise<CustomLectureResponse | null> {
  const timeoutMs = callbacks.timeoutMs ?? DEFAULT_CUSTOM_LECTURE_TIMEOUT_MS;
  const { signal, didTimeout, cleanup } = createTimedSignal(callbacks.signal, timeoutMs);
  try {
    const response = await apiFetch(apiUrl(CUSTOM_LECTURE_STREAM_PATH), {
      method: "POST",
      headers: buildHeaders("text/event-stream", callbacks.workspaceId),
      body: JSON.stringify(payload),
      signal,
      skipAuthRedirect: true,
    });
    if (!response.ok) {
      throw toHttpApiError(response);
    }

    const reader = response.body?.getReader();
    if (!reader) {
      // Fallback if environment returns a plain JSON body
      const contentType = response.headers.get("content-type") ?? "";
      if (contentType.includes("application/json")) {
        const lecture = (await response.json()) as CustomLectureResponse;
        callbacks.onVerifiedFacts?.(lecture.custom_meta.verified_facts);
        lecture.frames.forEach((frame, idx) => {
          callbacks.onFrameReady?.({
            frame_index: idx + 1,
            total_frames: lecture.frames.length,
            is_first_frame: idx === 0,
            frame,
          });
        });
        callbacks.onDone?.(lecture);
        return lecture;
      }
      throw new CustomLectureApiError("Streaming response body unavailable", {
        kind: "server",
      });
    }

    const decoder = new TextDecoder("utf-8");
    let buffer = "";
    let finalLecture: CustomLectureResponse | null = null;
    let lastDegraded: CustomLectureDegradedEvent | null = null;

    const dispatchFrame = (rawPart: string) => {
      const parsed = parseSseFrame(rawPart);
      if (!parsed || !parsed.data || typeof parsed.data !== "object") return;
      if (parsed.event === "verified_facts") {
        callbacks.onVerifiedFacts?.(parsed.data as VerifiedFactSheet);
      } else if (parsed.event === "degraded") {
        lastDegraded = parsed.data as CustomLectureDegradedEvent;
        callbacks.onDegraded?.(lastDegraded);
      } else if (parsed.event === "frame_ready") {
        callbacks.onFrameReady?.(parsed.data as CustomLectureFrameReadyEvent);
      } else if (parsed.event === "done") {
        finalLecture = parsed.data as CustomLectureResponse;
        callbacks.onDone?.(finalLecture);
      }
    };

    try {
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const parts = buffer.split(/\r?\n\r?\n/);
        buffer = parts.pop() ?? "";
        for (const part of parts) {
          dispatchFrame(part);
        }
      }
      buffer += decoder.decode(new Uint8Array(), { stream: false });
      if (buffer.trim()) {
        dispatchFrame(buffer);
      }
    } finally {
      reader.releaseLock();
    }

    if (!finalLecture && lastDegraded) {
      const reason = (lastDegraded as CustomLectureDegradedEvent).reason;
      const errKind: CustomLectureErrorKind =
        reason === "rate_limited_429"
          ? "rate_limited_429"
          : reason === "llm_timeout"
            ? "timeout"
            : "server";
      throw new CustomLectureApiError(
        (lastDegraded as CustomLectureDegradedEvent).message ||
          "Custom lecture stream terminated without final deck",
        { kind: errKind, status: errKind === "rate_limited_429" ? 429 : undefined },
      );
    }

    return finalLecture;
  } catch (err) {
    if (didTimeout()) {
      throw new CustomLectureApiError("Custom lecture stream timed out", {
        kind: "timeout",
      });
    }
    if (err instanceof CustomLectureApiError) throw err;
    if (callbacks.signal?.aborted) throw err;
    const classified = classifyCustomLectureError(err);
    throw new CustomLectureApiError(
      err instanceof Error ? err.message : "Network error",
      classified,
    );
  } finally {
    cleanup();
  }
}
