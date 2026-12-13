import type { VisualizeResult } from "@/lib/visualize-types";

export const OPEN_VISUAL_ARTIFACT_EVENT = "dt:open-visual-artifact";

export type VisualStatePrimitive = string | number | boolean;
export type VisualStateSnapshot = Record<string, VisualStatePrimitive>;

export interface VisualArtifactTabPayload {
  id: string;
  title: string;
  result: VisualizeResult;
}

export interface VisualizePromptObjectDetail {
  text?: string;
  state?: VisualStateSnapshot;
  title?: string;
  handled?: boolean;
}

export type VisualizePromptDetail = string | VisualizePromptObjectDetail;

const BLOCKED_KEYS = new Set(["__proto__", "constructor", "prototype"]);
const MAX_STATE_KEYS = 16;
const MAX_KEY_CHARS = 40;
const MAX_VALUE_CHARS = 80;
const MAX_TOTAL_STATE_CHARS = 600;

/**
 * Sanitize an untrusted iframe `state` object into a small, flat primitive map
 * safe to embed into a follow-up prompt without bloating or injecting markup.
 */
export function sanitizeVisualState(
  raw: unknown,
): VisualStateSnapshot | undefined {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return undefined;
  const entries = Object.entries(raw as Record<string, unknown>);
  if (entries.length === 0) return undefined;

  const out: VisualStateSnapshot = {};
  let totalChars = 0;
  let count = 0;

  for (const [rawKey, rawVal] of entries) {
    if (count >= MAX_STATE_KEYS) break;
    const key = String(rawKey).replace(/[\r\n\t]+/g, " ").trim().slice(0, MAX_KEY_CHARS);
    if (!key || BLOCKED_KEYS.has(key)) continue;

    let cleanVal: VisualStatePrimitive | null = null;
    if (typeof rawVal === "number" && Number.isFinite(rawVal)) {
      cleanVal = Number(rawVal.toFixed(4));
    } else if (typeof rawVal === "boolean") {
      cleanVal = rawVal;
    } else if (typeof rawVal === "string") {
      const s = rawVal.replace(/[\r\n\t]+/g, " ").trim().slice(0, MAX_VALUE_CHARS);
      if (s) cleanVal = s;
    } else if (Array.isArray(rawVal)) {
      const flat = rawVal
        .slice(0, 6)
        .map((v): string => {
          if (typeof v === "number") {
            return Number.isFinite(v) ? String(Number(v.toFixed(4))) : "";
          }
          if (typeof v === "boolean") return String(v);
          if (typeof v === "string") {
            return v.replace(/[\r\n\t]+/g, " ").trim();
          }
          return "";
        })
        .filter(Boolean)
        .join(", ")
        .slice(0, MAX_VALUE_CHARS);
      if (flat) cleanVal = `[${flat}]`;
    }

    if (cleanVal === null) continue;
    const pairLen = key.length + String(cleanVal).length + 3;
    if (totalChars + pairLen > MAX_TOTAL_STATE_CHARS) break;

    out[key] = cleanVal;
    totalChars += pairLen;
    count += 1;
  }

  return count > 0 ? out : undefined;
}

/**
 * Combine a learner follow-up prompt from an interactive visual with its live
 * parameter snapshot so the tutor immediately sees what values the learner set.
 */
export function formatVisualizePromptWithState(
  text: string,
  state?: VisualStateSnapshot,
  title?: string,
  options?: { maxTextChars?: number },
): string {
  const trimmedText = String(text || "").trim();
  const maxTextChars = options?.maxTextChars ?? 500;
  const cleanText = Number.isFinite(maxTextChars)
    ? trimmedText.slice(0, Math.max(0, maxTextChars))
    : trimmedText;
  if (!cleanText) return "";
  const safeState = sanitizeVisualState(state);
  if (!safeState) return cleanText;

  const pairs = Object.entries(safeState)
    .map(([k, v]) => `${k}=${String(v)}`)
    .join(", ");
  if (!pairs) return cleanText;

  const hasCjk = /[\u4e00-\u9fff]/.test(cleanText);
  const cleanTitle = String(title || "").replace(/[\r\n\t]+/g, " ").trim().slice(0, 60);
  const header = hasCjk
    ? cleanTitle
      ? `当前图解参数（${cleanTitle}）`
      : "当前图解参数"
    : cleanTitle
      ? `Visual state (${cleanTitle})`
      : "Visual state";
  return `${cleanText}\n[${header}: ${pairs}]`;
}

/** Request opening/focusing a visual artifact in the right-hand SessionViewerPanel. */
export function requestOpenVisualArtifactTab(
  payload: VisualArtifactTabPayload,
): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(
    new CustomEvent<VisualArtifactTabPayload>(OPEN_VISUAL_ARTIFACT_EVENT, {
      detail: payload,
    }),
  );
}

/** Subscribe to pin-to-canvas visual artifact requests. */
export function subscribeOpenVisualArtifactTab(
  handler: (payload: VisualArtifactTabPayload) => void,
): () => void {
  if (typeof window === "undefined") return () => {};
  const listener = (event: Event) => {
    const detail = (event as CustomEvent<VisualArtifactTabPayload>).detail;
    if (detail && typeof detail === "object" && detail.result) {
      handler(detail);
    }
  };
  window.addEventListener(OPEN_VISUAL_ARTIFACT_EVENT, listener);
  return () => window.removeEventListener(OPEN_VISUAL_ARTIFACT_EVENT, listener);
}

/**
 * Subscribe to `dt:visualize-prompt` events from inline or side-canvas visuals
 * (supporting both legacy plain-string and stateful `{ text, state, title }`
 * payloads while honoring the shared `detail.handled` receipt contract).
 */
export function subscribeVisualizePrompt(
  onPrefill: (formattedPrompt: string) => boolean | void,
): () => void {
  if (typeof window === "undefined") return () => {};
  const listener = (event: Event) => {
    const detail = (event as CustomEvent<VisualizePromptDetail>).detail;
    if (typeof detail === "string" && detail) {
      onPrefill(detail);
      return;
    }
    if (
      detail &&
      typeof detail === "object" &&
      !detail.handled &&
      typeof detail.text === "string" &&
      detail.text
    ) {
      const formatted = formatVisualizePromptWithState(
        detail.text,
        detail.state,
        detail.title,
      );
      if (formatted) {
        if (onPrefill(formatted) !== false) {
          detail.handled = true;
        }
      }
    }
  };
  window.addEventListener("dt:visualize-prompt", listener);
  return () => window.removeEventListener("dt:visualize-prompt", listener);
}
