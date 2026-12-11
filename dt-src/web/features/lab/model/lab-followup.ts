/**
 * Unified 3-way Socratic Lab-to-Loop follow-up dispatcher (ADR-LAB-2.0, D-LAB-3).
 *
 * Eliminates dead `dt:visualize-prompt` events outside `/chat` and enforces
 * prefill-only (ZERO accidental token-burning LLM sends) across all 3 host routes:
 * 1. `/chat`: dispatches `dt:visualize-prompt` with `{ text, handled: false }` receipt.
 * 2. `/learning/reading/*`: dispatches `dt-reading-ask` with `prefillOnly: true`.
 * 3. `/learning/lab` or `/learning/practice` (or unhandled fallback): saves `setPendingPrompt(prompt, "chat")`
 *    and navigates to `/chat/{sessionId}` or `/chat`.
 */

import { setPendingPrompt } from "@/lib/pending-prompt";
import {
  LAB_VISUALIZE_PROMPT_EVENT,
  type LabSocraticFollowupPacket,
  type VisualizePromptEventDetail,
} from "./lab-contracts";

const READER_ASK_EVENT_NAME = "dt-reading-ask";

export function buildLabFollowupPrompt(
  packet: LabSocraticFollowupPacket,
  zh: boolean,
): string {
  const lockedAntiSpoiler =
    packet.origin?.source === "practice_remediation" ||
    packet.origin?.source === "practice_step_audit";
  const antiSpoiler = lockedAntiSpoiler ? true : packet.socraticAntiSpoiler !== false;

  const summary =
    packet.summaryLines.filter(Boolean).join("；") || packet.title || packet.mode;
  const snapTag = packet.snapshotId ? ` [${packet.snapshotId}]` : "";

  if (zh) {
    const base = `我在实验台《${packet.title}》${snapTag} 探究了以下状态：${summary}。`;
    return antiSpoiler
      ? `${base}请先围绕这里的临界现象提 1–2 个苏格拉底式引导问题帮我排查思路，不要直接给出最终结论。`
      : `${base}请结合这些数值与图像特征，清晰剖析背后的数学机理与关键性质。`;
  }

  const base = `In Lab "${packet.title}"${snapTag} I explored: ${summary}.`;
  return antiSpoiler
    ? `${base} Please ask 1–2 Socratic guiding questions about the critical behavior here before giving any final conclusion.`
    : `${base} Please explain the underlying mathematical mechanism and key properties clearly.`;
}

function detectHostSurface(
  explicit?: LabSocraticFollowupPacket["hostSurface"],
): "chat" | "reading" | "lab" | "practice" {
  if (explicit) return explicit;
  if (typeof window === "undefined") return "lab";
  const path = window.location.pathname || "";
  if (path.startsWith("/chat")) return "chat";
  if (path.startsWith("/learning/reading")) return "reading";
  if (path.startsWith("/learning/practice") || path.startsWith("/learning/mastery")) {
    return "practice";
  }
  return "lab";
}

export function dispatchLabSocraticFollowup(
  packet: LabSocraticFollowupPacket,
  options?: {
    promptOverride?: string;
    zh?: boolean;
    navigate?: (href: string) => void;
  },
): { route: "chat_inline" | "reading_prefill" | "chat_navigate"; prompt: string } {
  const zh = options?.zh ?? true;
  const prompt = options?.promptOverride?.trim() || buildLabFollowupPrompt(packet, zh);
  if (typeof window === "undefined") {
    return { route: "chat_navigate", prompt };
  }

  const host = detectHostSurface(packet.hostSurface);

  // Route 1: On `/chat` -> dispatch receipt-checked `dt:visualize-prompt` (prefill only)
  if (host === "chat") {
    const detail: VisualizePromptEventDetail = {
      text: prompt,
      handled: false,
      snapshotId: packet.snapshotId,
    };
    window.dispatchEvent(
      new CustomEvent<VisualizePromptEventDetail>(LAB_VISUALIZE_PROMPT_EVENT, {
        detail,
      }),
    );
    if (detail.handled) {
      return { route: "chat_inline", prompt };
    }
  }

  // Route 2: On `/learning/reading/*` -> dispatch `READER_ASK_EVENT` with `prefillOnly: true` (0 LLM sends!)
  if (host === "reading") {
    window.dispatchEvent(
      new CustomEvent(READER_ASK_EVENT_NAME, {
        detail: {
          quote: packet.summaryLines[0] || packet.title,
          locator: packet.origin?.locator ?? 0,
          prompt,
          prefillOnly: true,
        },
      }),
    );
    return { route: "reading_prefill", prompt };
  }

  // Route 3: From `/learning/lab` or `/learning/practice` -> pending prompt slot + navigate to chat
  setPendingPrompt(prompt, "chat");
  const targetHref = packet.origin?.sessionId
    ? `/chat/${encodeURIComponent(packet.origin.sessionId)}`
    : "/chat";

  if (options?.navigate) {
    options.navigate(targetHref);
  } else {
    window.location.assign(targetHref);
  }
  return { route: "chat_navigate", prompt };
}
