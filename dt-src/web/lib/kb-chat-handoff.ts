import { browserStorage } from "@/shared/storage";

export type KbChatPresetAction =
  | "study_guide"
  | "diagnostic_quiz"
  | "concept_matrix";

const HANDOFF_KEY = "dt.kb.chatHandoff.v1";
const HANDOFF_TTL_MS = 2 * 60 * 1000;

export const MAX_STREAMING_MATERIAL_BYTES = 200 * 1024 * 1024;

const READABLE_DOC_RE = /\.(pdf|epub|md|markdown|txt|docx|pptx)$/i;

export function isReadableKbDocument(filename: string | null | undefined): boolean {
  return READABLE_DOC_RE.test(String(filename || "").trim());
}

export interface KbChatHandoffPayload {
  kbName: string;
  action: KbChatPresetAction;
  ts: number;
}

const ALLOWLISTED_ACTIONS = new Set<KbChatPresetAction>([
  "study_guide",
  "diagnostic_quiz",
  "concept_matrix",
]);

/**
 * Same-origin one-shot handoff from a Knowledge Base detail action into `/chat`.
 * Never reads arbitrary prompt text from URL query strings to prevent URL-based
 * prompt injection / unsolicited token burn.
 */
export function writeKbChatHandoff(
  kbName: string,
  action: KbChatPresetAction,
): void {
  const cleanKb = kbName.trim();
  if (!cleanKb || !ALLOWLISTED_ACTIONS.has(action)) return;
  const payload: KbChatHandoffPayload = {
    kbName: cleanKb,
    action,
    ts: Date.now(),
  };
  browserStorage.writeRaw("session", HANDOFF_KEY, JSON.stringify(payload));
}

export function consumeKbChatHandoff(
  expectedKbName: string,
): KbChatHandoffPayload | null {
  const raw = browserStorage.readRaw("session", HANDOFF_KEY);
  if (!raw) return null;
  browserStorage.removeRaw("session", HANDOFF_KEY);
  try {
    const parsed = JSON.parse(raw) as Partial<KbChatHandoffPayload>;
    if (
      typeof parsed.kbName !== "string" ||
      !ALLOWLISTED_ACTIONS.has(parsed.action as KbChatPresetAction) ||
      typeof parsed.ts !== "number"
    ) {
      return null;
    }
    if (Date.now() - parsed.ts > HANDOFF_TTL_MS) return null;
    if (expectedKbName && parsed.kbName !== expectedKbName) return null;
    return {
      kbName: parsed.kbName,
      action: parsed.action as KbChatPresetAction,
      ts: parsed.ts,
    };
  } catch {
    return null;
  }
}

export function promptForKbPresetAction(
  action: KbChatPresetAction,
  kbName: string,
  t: (key: string, opts?: Record<string, unknown>) => string,
): string {
  const title = kbName.trim();
  if (action === "study_guide") {
    return t("kbHandoff.studyGuidePrompt", { name: title });
  }
  if (action === "diagnostic_quiz") {
    return t("kbHandoff.diagnosticQuizPrompt", { name: title });
  }
  return t("kbHandoff.conceptMatrixPrompt", { name: title });
}

export function suggestKbNameFromFiles(files: File[]): string {
  const first = files[0]?.name || "study-pack";
  const stem = first.replace(/\.[^.]+$/, "").trim();
  const cleaned = stem.replace(/[\\/:*?"<>|]+/g, " ").replace(/\s+/g, " ").trim();
  return (cleaned || "study-pack").slice(0, 48);
}
