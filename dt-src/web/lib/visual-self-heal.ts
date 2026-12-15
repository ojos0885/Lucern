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
import { readDataSaverMode } from "@/shared/storage/data-saver";

export const MAX_AUTO_REPAIRS = 1;
export const VISUAL_REPAIR_FRAME_ID = "__lucern_visual_repair__";
/** Exceeds backend _VISUAL_REPAIR_TIMEOUT_SEC (75s) so reasoning repairs are not aborted at 45s. */
export const VISUAL_REPAIR_TIMEOUT_MS = 95_000;

export type VisualRuntimeErrorPhase =
  | "runtime_error"
  | "unhandled_rejection"
  | "blank_render";

export interface VisualRuntimeHealthFailure {
  phase: VisualRuntimeErrorPhase;
  message: string;
  line?: number;
  col?: number;
  stack?: string;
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
  if (readDataSaverMode()) return false;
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
  if (readDataSaverMode()) return null;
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

export function extractHtmlFromRepairResponse(raw: string): string {
  const text = String(raw || "").trim();
  if (!text) return "";

  const htmlFence = text.match(/```(?:html|htm)\s*\n?([\s\S]*?)```/i);
  if (htmlFence?.[1]?.trim()) return htmlFence[1].trim();

  const anyFence = text.match(/```[a-zA-Z0-9_-]*\s*\n?([\s\S]*?)```/);
  if (anyFence?.[1]?.trim() && /<[a-z!]/i.test(anyFence[1])) {
    return anyFence[1].trim();
  }

  const unclosedFence = text.match(/```(?:html|htm)?\s*\n([\s\S]+)$/i);
  if (unclosedFence?.[1]?.trim() && /<(?:!doctype|html|body|svg|div|canvas)\b/i.test(unclosedFence[1])) {
    return unclosedFence[1].trim();
  }

  const docMatch = text.match(/(<!doctype\s+html[\s\S]*<\/html>|<html\b[\s\S]*<\/html>)/i);
  if (docMatch?.[1]?.trim()) return docMatch[1].trim();

  return text;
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
    !lower.includes("<svg") &&
    !lower.includes("<canvas")
  ) {
    return false;
  }
  if (EXTERNAL_CDN_URL_RE.test(text) || EXTERNAL_SCRIPT_SRC_RE.test(text)) {
    return false;
  }
  return true;
}

const CANVAS_METHOD_MIN_ARGS: Record<string, number> = {
  moveTo: 2,
  lineTo: 2,
  quadraticCurveTo: 4,
  bezierCurveTo: 6,
  arc: 5,
};

function countTopLevelCallArgs(script: string, openParenIdx: number): { count: number; hasSpread: boolean } | null {
  let depthParen = 0;
  let depthBracket = 0;
  let depthBrace = 0;
  let quote: string | null = null;
  let commas = 0;
  let hasContent = false;
  let hasSpread = false;
  for (let i = openParenIdx; i < script.length; i += 1) {
    const ch = script[i];
    if (quote) {
      if (ch === "\\" && i + 1 < script.length) {
        i += 1;
        continue;
      }
      if (ch === quote) quote = null;
      continue;
    }
    if (ch === "'" || ch === '"' || ch === "`") {
      if (depthParen === 1 && depthBracket === 0 && depthBrace === 0) hasContent = true;
      quote = ch;
      continue;
    }
    if (ch === "(") {
      depthParen += 1;
      continue;
    }
    if (ch === ")") {
      depthParen -= 1;
      if (depthParen === 0) {
        return { count: hasContent ? commas + 1 : 0, hasSpread };
      }
      continue;
    }
    if (depthParen === 1) {
      if (ch === "[") depthBracket += 1;
      else if (ch === "]" && depthBracket > 0) depthBracket -= 1;
      else if (ch === "{") depthBrace += 1;
      else if (ch === "}" && depthBrace > 0) depthBrace -= 1;
      else if (ch === "," && depthBracket === 0 && depthBrace === 0) {
        commas += 1;
      } else if (
        ch === "." &&
        depthBracket === 0 &&
        depthBrace === 0 &&
        script.slice(i, i + 3) === "..."
      ) {
        hasSpread = true;
        hasContent = true;
      } else if (!/\s/.test(ch)) {
        hasContent = true;
      }
    }
  }
  return null;
}

function findUnderArityCanvasCallIndex(
  joinedScripts: string,
  failure: VisualRuntimeHealthFailure,
): number {
  const msg = String(failure.message || "");
  if (!/CanvasRenderingContext2D|arguments?\s+required/i.test(msg)) return -1;
  const methodMatch = msg.match(/\b(moveTo|lineTo|quadraticCurveTo|bezierCurveTo|arc)\b/);
  if (!methodMatch) return -1;
  const method = methodMatch[1];
  const minArgs = CANVAS_METHOD_MIN_ARGS[method];
  if (!minArgs) return -1;
  const needle = `.${method}(`;
  let from = 0;
  while (from < joinedScripts.length) {
    const idx = joinedScripts.indexOf(needle, from);
    if (idx < 0) break;
    const openParen = idx + needle.length - 1;
    const parsed = countTopLevelCallArgs(joinedScripts, openParen);
    if (parsed && !parsed.hasSpread && parsed.count < minArgs) {
      return idx;
    }
    from = openParen + 1;
  }
  return -1;
}

function extractErrorAnchorSymbols(failure: VisualRuntimeHealthFailure): string[] {
  const symbols: string[] = [];
  const pushSym = (sym: string | undefined) => {
    const clean = String(sym || "").trim();
    if (
      clean.length >= 2 &&
      clean.length <= 64 &&
      /^[A-Za-z_$][\w$.]*$/.test(clean) &&
      !symbols.includes(clean)
    ) {
      symbols.push(clean);
    }
  };
  // Prioritize stack frame function names (e.g. `drawSecant`) ahead of generic
  // Canvas API method names (`moveTo`/`lineTo`) that may appear earlier in valid
  // helpers like `drawAxes()`.
  const stack = String(failure.stack || "");
  for (const m of stack.matchAll(/\bat\s+([A-Za-z_$][\w$]{1,48})\s*\(/g)) {
    if (m[1] !== "eval" && m[1] !== "Function" && m[1] !== "Object" && m[1] !== "HTMLButtonElement") {
      pushSym(m[1]);
    }
  }
  const msg = String(failure.message || "");
  for (const m of msg.matchAll(/\b([A-Za-z_$][\w$]{1,48})\s+is\s+not\s+(?:defined|a\s+function)/gi)) {
    pushSym(m[1]);
  }
  for (const m of msg.matchAll(/['"`]([A-Za-z_$][\w$]{1,48})['"`]/g)) {
    if (!(m[1] in CANVAS_METHOD_MIN_ARGS)) {
      pushSym(m[1]);
    }
  }
  if (/CanvasRenderingContext2D/i.test(msg)) {
    for (const m of msg.matchAll(/\b(moveTo|lineTo|quadraticCurveTo|bezierCurveTo|arc|beginPath|stroke|fill)\b/g)) {
      pushSym(m[1]);
    }
  }
  for (const m of msg.matchAll(/['"`]([A-Za-z_$][\w$]{1,48})['"`]/g)) {
    pushSym(m[1]);
  }
  return symbols;
}

function sliceErrorFocusedScript(
  joinedScripts: string,
  maxScriptBudget: number,
  symbols: string[],
  failure: VisualRuntimeHealthFailure,
): { focused: string; overflow: string } {
  if (joinedScripts.length <= maxScriptBudget) {
    return { focused: joinedScripts, overflow: "" };
  }

  // 1. Prefer the exact under-arity Canvas 2D call site over earlier valid calls.
  let hitIdx = findUnderArityCanvasCallIndex(joinedScripts, failure);

  // 2. Otherwise locate the highest-priority stack/error symbol.
  if (hitIdx < 0) {
    for (const sym of symbols) {
      const fnIdx = joinedScripts.search(new RegExp(`\\bfunction\\s+${sym}\\s*\\(`));
      if (fnIdx >= 0) {
        hitIdx = fnIdx;
        break;
      }
      const callIdx = joinedScripts.indexOf(`.${sym}(`);
      if (callIdx >= 0) {
        hitIdx = callIdx;
        break;
      }
      const bareIdx = joinedScripts.indexOf(sym);
      if (bareIdx >= 0) {
        hitIdx = bareIdx;
        break;
      }
    }
  }

  // 3. Fallback to approximate script line offset when failure.line is available.
  if (hitIdx < 0 && typeof failure.line === "number" && failure.line > 1) {
    const lines = joinedScripts.split("\n");
    if (lines.length > 10) {
      const approxIdx = Math.min(lines.length - 1, Math.max(0, Math.floor(failure.line) - 1));
      hitIdx = lines.slice(0, approxIdx).join("\n").length;
    }
  }

  if (hitIdx >= 0 && hitIdx < maxScriptBudget - 120) {
    const headLen = maxScriptBudget - 24;
    return {
      focused: joinedScripts.slice(0, headLen) + "\n/* ... */\n</script>",
      overflow: joinedScripts.slice(headLen, headLen + 1480),
    };
  }

  if (hitIdx >= 0) {
    const headLen = Math.min(420, Math.floor(maxScriptBudget * 0.25));
    const windowBudget = Math.max(480, maxScriptBudget - headLen - 48);
    const winStart = Math.max(headLen, hitIdx - Math.floor(windowBudget * 0.45));
    const winEnd = Math.min(joinedScripts.length, winStart + windowBudget);
    const focused =
      joinedScripts.slice(0, headLen) +
      "\n/* ... */\n" +
      joinedScripts.slice(winStart, winEnd) +
      (winEnd < joinedScripts.length ? "\n/* ... */\n</script>" : "");
    const overflowStart = Math.min(joinedScripts.length, winEnd);
    const overflow =
      overflowStart < joinedScripts.length
        ? joinedScripts.slice(overflowStart, overflowStart + 1480)
        : joinedScripts.slice(headLen, Math.min(winStart, headLen + 1480));
    return { focused, overflow };
  }

  const headLen = Math.floor(maxScriptBudget * 0.5);
  const tailLen = Math.max(360, maxScriptBudget - headLen - 24);
  return {
    focused:
      joinedScripts.slice(0, headLen) +
      "\n/* ... */\n" +
      joinedScripts.slice(joinedScripts.length - tailLen),
    overflow: joinedScripts.slice(headLen, Math.min(joinedScripts.length - tailLen, headLen + 1480)),
  };
}

export function buildVisualRepairBtwBody(input: VisualRepairRequestInput): {
  question: string;
  context_excerpt: string;
  frame_id: string;
  language: "zh" | "en";
  derivation_anchor?: string;
  anchor_excerpt?: string;
} {
  const cleanTitle = String(input.title || "Interactive Visual").trim().slice(0, 120);
  const cleanDesc = String(input.description || "").trim().slice(0, 240);
  const cleanErr = String(input.failure.message || input.failure.phase)
    .replace(/[\r\n\t]+/g, " ")
    .trim()
    .slice(0, 320);
  const locHint =
    typeof input.failure.line === "number" && input.failure.line > 0
      ? `Line ${Math.floor(input.failure.line)}${
          typeof input.failure.col === "number" && input.failure.col > 0
            ? `:${Math.floor(input.failure.col)}`
            : ""
        }`
      : "";
  const cleanStack = String(input.failure.stack || "")
    .replace(/[\r\n\t]+/g, " ")
    .trim()
    .slice(0, 200);
  const derivationAnchor = [locHint, cleanStack].filter(Boolean).join(" | ").slice(0, 240);

  const question = [
    `Fix sandboxed HTML widget "${cleanTitle}".`,
    `Failure phase: ${input.failure.phase}.`,
    `Observed error: ${cleanErr}.`,
    locHint ? `Error location: ${locHint}.` : "",
    cleanDesc ? `Intended behavior: ${cleanDesc}.` : "",
    "Return a complete, self-contained HTML document with zero external CDN URLs and visible interactive content.",
  ]
    .filter(Boolean)
    .join(" ")
    .slice(0, 980);

  // Keep BOTH key body structure AND error-focused author <script> blocks within the 3000-char /btw budget.
  // Slicing only from the start of <script> drops draw()/moveTo() calls located near the bottom.
  const rawHtml = String(input.html || "").trim();
  let excerpt = rawHtml;
  let anchorExcerpt = "";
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
      const maxScriptBudget = 1850;
      const symbols = extractErrorAnchorSymbols(input.failure);
      const { focused, overflow } = sliceErrorFocusedScript(
        joinedScripts,
        maxScriptBudget,
        symbols,
        input.failure,
      );
      const remainingForBody = Math.max(400, 2900 - focused.length - 32);
      const bodyPart = bodyNoScripts.slice(0, remainingForBody);
      excerpt = `${bodyPart}\n<!-- author scripts -->\n${focused}`;
      if (overflow.trim()) {
        anchorExcerpt = overflow.trim().slice(0, 1480);
      } else if (bodyNoScripts.length > remainingForBody) {
        anchorExcerpt = bodyNoScripts.slice(remainingForBody, remainingForBody + 1480);
      }
    } else {
      excerpt = bodyRaw.slice(0, 2900);
      if (bodyRaw.length > 2900) {
        anchorExcerpt = bodyRaw.slice(2900, 2900 + 1480);
      }
    }
  }

  return {
    question,
    context_excerpt: excerpt.slice(0, 2950),
    frame_id: VISUAL_REPAIR_FRAME_ID,
    language: input.language === "en" ? "en" : "zh",
    ...(derivationAnchor ? { derivation_anchor: derivationAnchor } : {}),
    ...(anchorExcerpt ? { anchor_excerpt: anchorExcerpt } : {}),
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
        timeoutMs: VISUAL_REPAIR_TIMEOUT_MS,
        fallbackMessage: "Visual self-heal failed",
      } as never,
    )) as unknown as BtwRepairResponse;

    if (!res || res.status !== "ok" || typeof res.answer !== "string") {
      return {
        ok: false,
        reason: res?.status || "repair_unavailable",
      };
    }

    const candidate = extractHtmlFromRepairResponse(res.answer);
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
