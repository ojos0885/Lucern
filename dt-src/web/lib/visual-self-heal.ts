/**
 * Per-visual single-attempt silent self-heal controller for sandboxed HTML widgets.
 *
 * Enforces an unbreakable retry ceiling (`MAX_AUTO_REPAIRS = 1`) keyed per visual
 * identity so a broken widget can trigger at most ONE silent repair request and
 * never enter an infinite repair loop. If repair fails or the repaired widget
 * still reports a runtime/blank-render failure, the host degrades honestly to a
 * readable explanation card.
 */

import { apiRequest } from "@/shared/api/typed-client";

export const MAX_AUTO_REPAIRS = 1;
export const VISUAL_REPAIR_FRAME_ID = "__lucern_visual_repair__";

export type VisualRuntimeErrorPhase =
  | "runtime_error"
  | "unhandled_rejection"
  | "blank_render";

export interface VisualRuntimeHealthFailure {
  phase: VisualRuntimeErrorPhase;
  message: string;
}

export interface VisualRepairRequestInput {
  visualKey: string;
  title?: string;
  description?: string;
  html: string;
  failure: VisualRuntimeHealthFailure;
  language?: "zh" | "en";
}

export interface VisualRepairResult {
  ok: boolean;
  repairedHtml?: string;
  reason?: string;
}

const EXTERNAL_CDN_URL_RE =
  /https?:\/\/(?:fonts\.googleapis\.com|fonts\.gstatic\.com|cdn\.jsdelivr\.net|unpkg\.com|cdnjs\.cloudflare\.com)/i;
const EXTERNAL_SCRIPT_SRC_RE =
  /<script\b[^>]*\bsrc\s*=\s*(?:["']https?:\/\/[^"']+["']|https?:\/\/[^\s>]+)/i;

interface VisualRepairSlotState {
  attempts: number;
  inFlight?: Promise<VisualRepairResult>;
  settled?: VisualRepairResult;
}

const repairStateByVisual = new Map<string, VisualRepairSlotState>();

export function buildVisualRepairKey(visualId: string | undefined, html: string): string {
  const idPart = String(visualId || "").trim();
  const full = String(html || "");
  let h = 0x811c9dc5;
  for (let i = 0; i < full.length; i += 1) {
    h ^= full.charCodeAt(i);
    h = Math.imul(h, 0x01000193);
  }
  const hash = (h >>> 0).toString(16).padStart(8, "0");
  return idPart ? `${idPart}:${full.length}:${hash}` : `anon:${full.length}:${hash}`;
}

export function getAutoRepairAttempts(visualKey: string): number {
  return repairStateByVisual.get(visualKey)?.attempts ?? 0;
}

export function canAttemptAutoRepair(
  visualKey: string,
  maxAutoRepairs: number = MAX_AUTO_REPAIRS,
): boolean {
  const cap = Math.min(MAX_AUTO_REPAIRS, Math.max(0, Math.floor(maxAutoRepairs)));
  return getAutoRepairAttempts(visualKey) < cap;
}

/**
 * Atomically claim one auto-repair slot for `visualKey`.
 * Returns `true` ONLY for the first claim (up to `MAX_AUTO_REPAIRS = 1`),
 * preventing both sequential loops and concurrent duplicate error triggers.
 */
export function claimAutoRepairSlot(
  visualKey: string,
  maxAutoRepairs: number = MAX_AUTO_REPAIRS,
): boolean {
  if (!canAttemptAutoRepair(visualKey, maxAutoRepairs)) return false;
  const existing = repairStateByVisual.get(visualKey);
  if (existing) {
    existing.attempts += 1;
  } else {
    repairStateByVisual.set(visualKey, { attempts: 1 });
  }
  return true;
}

/**
 * Run at most ONE auto-repair per `visualKey` (capped at `MAX_AUTO_REPAIRS = 1`),
 * sharing the in-flight or settled result across React StrictMode remounts so an
 * unmount-before-resolve never wastes the single repair slot or triggers a 2nd request.
 * Returns `null` when `maxAutoRepairs <= 0` or the slot was claimed externally without a promise.
 */
export function runVisualRepairOnce(
  visualKey: string,
  maxAutoRepairs: number,
  runner: () => Promise<VisualRepairResult>,
): Promise<VisualRepairResult> | null {
  const cap = Math.min(MAX_AUTO_REPAIRS, Math.max(0, Math.floor(maxAutoRepairs)));
  if (cap <= 0) return null;

  const existing = repairStateByVisual.get(visualKey);
  if (existing?.settled) {
    return Promise.resolve(existing.settled);
  }
  if (existing?.inFlight) {
    return existing.inFlight;
  }
  if ((existing?.attempts ?? 0) >= cap) {
    return null;
  }

  const slot: VisualRepairSlotState = existing ?? { attempts: 0 };
  slot.attempts += 1;
  const promise = Promise.resolve()
    .then(runner)
    .catch((err): VisualRepairResult => ({
      ok: false,
      reason: err instanceof Error ? err.message : "repair_request_failed",
    }))
    .then((result) => {
      slot.settled = result;
      slot.inFlight = undefined;
      return result;
    });
  slot.inFlight = promise;
  repairStateByVisual.set(visualKey, slot);
  return promise;
}

export function markVisualRepairFailed(visualKey: string, reason: string): void {
  const existing = repairStateByVisual.get(visualKey);
  if (existing) {
    existing.attempts = Math.max(existing.attempts, MAX_AUTO_REPAIRS);
    existing.inFlight = undefined;
    existing.settled = { ok: false, reason };
  } else {
    repairStateByVisual.set(visualKey, {
      attempts: MAX_AUTO_REPAIRS,
      settled: { ok: false, reason },
    });
  }
}

export function resetVisualSelfHealForTest(): void {
  repairStateByVisual.clear();
}

export function isSafeRepairedHtml(html: string): boolean {
  const text = String(html || "").trim();
  if (!text) return false;
  const lower = text.toLowerCase();
  if (
    !lower.includes("<html") &&
    !lower.includes("<!doctype") &&
    !lower.includes("<body") &&
    !lower.includes("<div") &&
    !lower.includes("<svg")
  ) {
    return false;
  }
  if (EXTERNAL_CDN_URL_RE.test(text) || EXTERNAL_SCRIPT_SRC_RE.test(text)) {
    return false;
  }
  return true;
}

export function buildVisualRepairBtwBody(input: VisualRepairRequestInput): {
  question: string;
  context_excerpt: string;
  frame_id: string;
  language: "zh" | "en";
} {
  const cleanTitle = String(input.title || "Interactive Visual").trim().slice(0, 120);
  const cleanDesc = String(input.description || "").trim().slice(0, 240);
  const cleanErr = String(input.failure.message || input.failure.phase)
    .replace(/[\r\n\t]+/g, " ")
    .trim()
    .slice(0, 320);

  const question = [
    `Fix sandboxed HTML widget "${cleanTitle}".`,
    `Failure phase: ${input.failure.phase}.`,
    `Observed error: ${cleanErr}.`,
    cleanDesc ? `Intended behavior: ${cleanDesc}.` : "",
    "Return a complete, self-contained HTML document with zero external CDN URLs and visible interactive content.",
  ]
    .filter(Boolean)
    .join(" ")
    .slice(0, 980);

  // Keep BOTH key body structure AND author <script> blocks within the 3000-char /btw budget.
  // Simply slicing the start of <body> cuts off the <script> at the bottom where runtime errors live.
  const rawHtml = String(input.html || "").trim();
  let excerpt = rawHtml;
  if (rawHtml.length > 2900) {
    const scriptMatches = Array.from(
      rawHtml.matchAll(/<script\b[^>]*>[\s\S]*?<\/script>/gi),
      (m) => m[0],
    ).filter(
      (blk) =>
        !/data-dt-(?:bridge|health-early|katex)/i.test(blk) &&
        !/data-lucern-kit/i.test(blk),
    );
    const bodyIdx = rawHtml.toLowerCase().indexOf("<body");
    const bodyRaw = bodyIdx >= 0 ? rawHtml.slice(bodyIdx) : rawHtml;
    const bodyNoScripts = bodyRaw
      .replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi, "")
      .replace(/\s{2,}/g, " ")
      .trim();

    if (scriptMatches.length > 0) {
      const joinedScripts = scriptMatches.join("\n");
      const maxScriptBudget = 1750;
      const scriptPart =
        joinedScripts.length > maxScriptBudget
          ? joinedScripts.slice(0, maxScriptBudget - 24) + "\n/* ... */\n</script>"
          : joinedScripts;
      const remainingForBody = Math.max(400, 2900 - scriptPart.length - 32);
      const bodyPart = bodyNoScripts.slice(0, remainingForBody);
      excerpt = `${bodyPart}\n<!-- author scripts -->\n${scriptPart}`;
    } else {
      excerpt = bodyRaw.slice(0, 2900);
    }
  }

  return {
    question,
    context_excerpt: excerpt.slice(0, 2950),
    frame_id: VISUAL_REPAIR_FRAME_ID,
    language: input.language === "en" ? "en" : "zh",
  };
}

interface BtwRepairResponse {
  answer?: string;
  status?: "ok" | "no_llm_configured" | "error";
}

export async function requestSilentVisualRepair(
  input: VisualRepairRequestInput,
): Promise<VisualRepairResult> {
  const body = buildVisualRepairBtwBody(input);
  try {
    const res = (await apiRequest(
      "post",
      "/api/chat/btw" as never,
      {
        body,
        fallbackMessage: "Visual self-heal failed",
      } as never,
    )) as unknown as BtwRepairResponse;

    if (!res || res.status !== "ok" || typeof res.answer !== "string") {
      return {
        ok: false,
        reason: res?.status || "repair_unavailable",
      };
    }

    const candidate = res.answer.trim();
    if (!isSafeRepairedHtml(candidate)) {
      return { ok: false, reason: "unsafe_or_empty_html" };
    }
    return { ok: true, repairedHtml: candidate };
  } catch (err) {
    return {
      ok: false,
      reason: err instanceof Error ? err.message : "repair_request_failed",
    };
  }
}
