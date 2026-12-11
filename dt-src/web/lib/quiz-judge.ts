import { wsUrl } from "@/lib/api";
import { readOperationUsageReceipt, type OperationUsageReceipt } from "@/lib/operation-usage";
import { parseModelThinkingSegments } from "@/lib/think-segments";

export interface QuizJudgeImage {
  /** Base64 of the freshly-picked image (no ``data:`` prefix). */
  base64: string | null;
  /** AttachmentStore URL for a previously persisted image. */
  url: string | null;
  filename: string;
  mime_type: string;
}

export interface QuizJudgeRequest {
  question: string;
  question_type: string;
  options: Record<string, string> | null;
  correct_answer: string;
  explanation: string;
  user_answer: string;
  /** Multi-image list — backend builds a multimodal user message from this. */
  user_answer_images: QuizJudgeImage[];
  language: string;
  session_id?: string;
}

export interface QuizJudgeHandle {
  close: () => void;
  cancel: () => void;
}

export interface QuizJudgeHandlers {
  onStart?: () => void;
  onChunk: (chunk: string) => void;
  onDone: (finalText: string, receipt?: OperationUsageReceipt) => void;
  onError: (message: string, receipt?: OperationUsageReceipt) => void;
}

export function startQuizJudge(
  payload: QuizJudgeRequest,
  handlers: QuizJudgeHandlers,
): QuizJudgeHandle {
  const ws = new WebSocket(wsUrl("/ws/questions/judge"));
  let buffer = "";
  let finished = false;
  let idleTimer: ReturnType<typeof setTimeout> | undefined;

  const clearIdleTimer = () => {
    if (idleTimer) clearTimeout(idleTimer);
    idleTimer = undefined;
  };

  const armIdleTimer = () => {
    clearIdleTimer();
    idleTimer = setTimeout(() => {
      finalize("error", "AI judge timed out. Please try again.");
    }, 2 * 60_000);
  };

  const finalize = (kind: "done" | "error", message?: string, receipt?: OperationUsageReceipt) => {
    if (finished) return;
    finished = true;
    clearIdleTimer();
    if (kind === "done") {
      handlers.onDone(buffer, receipt);
    } else {
      handlers.onError(message ?? "AI judge failed.", receipt);
    }
    try {
      ws.close();
    } catch {
      /* ignore */
    }
  };

  ws.onopen = () => {
    armIdleTimer();
    try {
      ws.send(JSON.stringify(payload));
    } catch (err) {
      finalize("error", err instanceof Error ? err.message : String(err));
    }
  };

  ws.onmessage = (ev) => {
    if (finished) return;
    armIdleTimer();
    let frame: { type?: string; content?: string; usage_receipt?: unknown };
    try {
      frame = JSON.parse(ev.data);
    } catch {
      return;
    }
    if (frame.type === "started") {
      handlers.onStart?.();
      return;
    }
    if (frame.type === "text" && typeof frame.content === "string") {
      buffer += frame.content;
      handlers.onChunk(frame.content);
      return;
    }
    if (frame.type === "done") {
      finalize("done", undefined, readOperationUsageReceipt(frame.usage_receipt));
      return;
    }
    if (frame.type === "error") {
      finalize("error", frame.content || "AI judge failed.", readOperationUsageReceipt(frame.usage_receipt));
    }
  };

  ws.onerror = () => {
    finalize("error", "AI judge connection error.");
  };

  ws.onclose = () => {
    if (!finished) {
      finalize("error", "AI judge connection closed unexpectedly.");
    }
  };

  return {
    close: () => {
      if (!finished) {
        finished = true;
      }
      clearIdleTimer();
      try {
        ws.close();
      } catch {
        /* ignore */
      }
    },
    cancel: () => finalize("error", "AI judgment stopped."),
  };
}

/**
 * T14: the judge ends its reply with a machine-readable block. The prose stays
 * for the learner; the block only names the verdict and the single most
 * important problem so the UI can show 「条件遗漏 / 计算错误 / 证明缺口」 and,
 * when the model genuinely cannot decide, 「待确认」 instead of a wrong mark.
 *
 * The block is kept in the persisted `ai_judgment` text on purpose: reloading
 * the page re-parses it, so the labels cannot drift from the prose they
 * describe. Rendering always goes through `visibleJudgeText`.
 */
const META_START = "<<judge-meta";

export type JudgeVerdict = "correct" | "partial" | "incorrect" | "unclear" | "";
export type JudgeCategory =
  | "condition_missing"
  | "calculation_error"
  | "proof_gap"
  | "none"
  | "unclear"
  | "";

export interface JudgeMeta {
  /** Prose without the machine block (safe to render as markdown). */
  text: string;
  verdict: JudgeVerdict;
  category: JudgeCategory;
  /** False when the model ignored the block; verdict/category then come from the prose. */
  hasMeta: boolean;
}

function normalizeVerdict(value: string): JudgeVerdict {
  return value === "correct" || value === "partial" || value === "incorrect" || value === "unclear"
    ? value
    : "";
}

function normalizeCategory(value: string): JudgeCategory {
  return value === "condition_missing" ||
    value === "calculation_error" ||
    value === "proof_gap" ||
    value === "none" ||
    value === "unclear"
    ? value
    : "";
}

function judgmentProse(raw: string): string {
  let prose = "";
  for (const segment of parseModelThinkingSegments(raw)) {
    if (segment.kind === "text") prose += segment.content;
  }
  return prose;
}

/** Hide drafting and the machine block without changing the persisted text. */
export function visibleJudgeText(raw: string): string {
  const prose = judgmentProse(raw);
  const start = prose.indexOf(META_START);
  return (start >= 0 ? prose.slice(0, start) : prose).replace(/\s+$/, "");
}

export function parseJudgeMeta(raw: string): JudgeMeta {
  const prose = judgmentProse(raw);
  const start = prose.indexOf(META_START);
  if (start < 0) {
    // Older judgments (stored before T14) have no block. Their first line still
    // opens with ✅/⚠️/❌, so the label degrades to what the text actually says
    // rather than to a guessed verdict.
    const firstLine = prose.trimStart().split("\n")[0] ?? "";
    const verdict: JudgeVerdict = firstLine.includes("✅")
      ? "correct"
      : firstLine.includes("⚠️")
        ? "partial"
        : firstLine.includes("❌")
          ? "incorrect"
          : "";
    return { text: prose.replace(/\s+$/, ""), verdict, category: "", hasMeta: false };
  }
  const rest = prose.slice(start);
  const close = rest.indexOf(">>");
  const block = close >= 0 ? rest.slice(0, close) : rest;
  return {
    text: prose.slice(0, start).replace(/\s+$/, ""),
    verdict: normalizeVerdict(/verdict:\s*([a-z_]+)/i.exec(block)?.[1]?.toLowerCase() ?? ""),
    category: normalizeCategory(/category:\s*([a-z_]+)/i.exec(block)?.[1]?.toLowerCase() ?? ""),
    hasMeta: true,
  };
}

export function readFileAsBase64(
  file: File,
): Promise<{ base64: string; mime: string; name: string }> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = reader.result;
      if (typeof result !== "string") {
        reject(new Error("Failed to read file"));
        return;
      }
      const comma = result.indexOf(",");
      const base64 = comma >= 0 ? result.slice(comma + 1) : result;
      resolve({
        base64,
        mime: file.type || "image/png",
        name: file.name || "answer.png",
      });
    };
    reader.onerror = () =>
      reject(reader.error ?? new Error("Failed to read file"));
    reader.readAsDataURL(file);
  });
}
