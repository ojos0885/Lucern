"use client";

import {
  useCallback,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent as ReactKeyboardEvent,
} from "react";
import { createPortal } from "react-dom";
import {
  AlertCircle,
  Check,
  Copy,
  GitBranch,
  Loader2,
  Send,
  ShieldAlert,
  Sparkles,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import Markdown from "@/components/common/MarkdownRenderer";
import { copyText } from "@/lib/clipboard";
import { isImeComposing } from "@/lib/ime";
import { useImeComposing } from "@/lib/use-ime-composing";
import { requestJson } from "@/shared/api/client";
import { InlineMathText, safeMathSlice } from "@/shared/ui/InlineMathText";

export interface StepBranchAnchor {
  stepIndex: number;
  label: string;
  excerpt: string;
  anchorId?: string;
}

export interface StepBranchRequestPayload {
  question: string;
  context_excerpt?: string;
  parent_session_id?: string;
  material_id?: string;
  locator?: string;
  step_scaffold_session_id?: string;
  frame_id?: string;
  step_index?: number;
  derivation_anchor?: string;
  anchor_excerpt?: string;
  language: "zh" | "en";
}

export interface StepBranchBtwResponse {
  answer: string;
  spoiler_guarded: boolean;
  spoiler_notice: string;
  status: "ok" | "no_llm_configured" | "error";
  copyable_prompt: string;
  latency_ms: number;
  source?: "llm" | "prebaked_offline" | "fallback";
  jump_anchor_id?: string | null;
  core_memory_card_text?: string;
}

export interface StepBranchDrawerProps {
  open: boolean;
  onClose: () => void;
  sourceText?: string;
  anchors?: readonly StepBranchAnchor[];
  initialStepIndex?: number | null;
  initialAnchor?: StepBranchAnchor | null;
  parentSessionId?: string | null;
  materialId?: string | null;
  locator?: number | string | null;
  stepScaffoldSessionId?: string | null;
  frameId?: string | null;
  language?: string;
  onSubmitBranch?: (
    payload: StepBranchRequestPayload,
    options?: { signal?: AbortSignal },
  ) => Promise<StepBranchBtwResponse>;
}

interface BranchExchange {
  id: string;
  stepIndex: number | null;
  anchorLabel: string;
  question: string;
  response: StepBranchBtwResponse | null;
  error: string | null;
}

const COPY = {
  zh: {
    title: "步级支线追问",
    zeroPollutionBadge: "不写入主对话",
    escHint: "Esc",
    closeAria: "关闭步级支线追问",
    selectStepLabel: "选择要追问的步骤或等式",
    stepPrefix: "第",
    stepSuffix: "步",
    currentExcerptLabel: "当前锚定推导",
    emptyGuide:
      "选定上方某一步或某条等式，在这里展开局部追问；关闭后直接回到主线，不打断原对话上下文。",
    quickStarters: [
      "这一步变形为什么成立？",
      "换一个更直观的类比讲这一步",
      "这一步最容易踩什么坑？",
    ],
    inputPlaceholder: "针对这一步继续追问...",
    inputAria: "输入针对当前步骤的追问",
    submitLabel: "追问",
    submitAria: "发送步级追问",
    thinkingLabel: "正在围绕当前步骤整理短答...",
    errorFallback: "当前无法完成这次步级追问，请稍后重试。",
    copyPromptLabel: "复制防剧透提示词",
    copiedLabel: "已复制",
    clearBranchLabel: "清空本支线",
    returnMainLabel: "返回主线",
    fallbackAnchorLabel: "当前推导片段",
    equationPrefix: "等式",
    sectionPrefix: "要点 ",
    paragraphPrefix: "段落 ",
  },
  en: {
    title: "Step Branch Q&A",
    zeroPollutionBadge: "Local only",
    escHint: "Esc",
    closeAria: "Close step branch drawer",
    selectStepLabel: "Pick a derivation step or equation",
    stepPrefix: "Step ",
    stepSuffix: "",
    currentExcerptLabel: "Anchored derivation",
    emptyGuide:
      "Pick a step or equation above to ask a focused side-question here. Closing returns cleanly without polluting the main thread.",
    quickStarters: [
      "Why is this step valid?",
      "Give an intuitive analogy for this step",
      "What is the most common slip here?",
    ],
    inputPlaceholder: "Ask about this step or equation...",
    inputAria: "Ask a side-question about the selected step",
    submitLabel: "Ask",
    submitAria: "Send step branch question",
    thinkingLabel: "Checking this step...",
    errorFallback: "Could not answer this step right now. Please try again.",
    copyPromptLabel: "Copy spoiler-safe prompt",
    copiedLabel: "Copied",
    clearBranchLabel: "Clear branch",
    returnMainLabel: "Back to thread",
    fallbackAnchorLabel: "Current derivation excerpt",
    equationPrefix: "Equation",
    sectionPrefix: "Point ",
    paragraphPrefix: "Section ",
  },
} as const;

const FENCE_STRIP_RE = /```[\s\S]*?(?:```|$)/g;
const NUMBERED_STEP_RE =
  /^\s*(?:(?:第\s*([1-9]\d?)\s*步|Step\s*([1-9]\d?)|([1-9]\d?)(?:\.(?!\d)\s+|[、)）]\s*)|[（(]([1-9]\d?)[)）]|([①②③④⑤⑥]))\s*[:：\-—]?\s*)(.+)$/i;
const CIRCLED_INDEX_MAP: Record<string, number> = {
  "①": 1,
  "②": 2,
  "③": 3,
  "④": 4,
  "⑤": 5,
  "⑥": 6,
};
const DISPLAY_MATH_BLOCK_RE = /\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\]/g;
const INLINE_MATH_SPAN_RE =
  /(?<!\\)\$(?!\s)((?:\\.|[^$\\\n])+?)(?<!\s)\$|\\\(([\s\S]+?)\\\)/g;
const MATH_RELATION_OP_RE = /(?:=|\\Rightarrow|\\implies|\\to|\\le|\\ge|\\approx|\\equiv)/;
const BARE_EQUATION_RE =
  /(?:^|[\s，,；;：(（])[A-Za-z][A-Za-z0-9_()^'/\s]{0,18}\s*=\s*(?:[-+0-9A-Za-z\\(])[^\s]{0,60}/;
const URL_LIKE_RE = /https?:\/\/|www\.|\?[a-z0-9_]+=/i;
const CONCEPT_HEADING_RE = /^\s*#{1,4}\s+(.+)$/;
const CONCEPT_BULLET_RE = /^\s*[-*•]\s+(.+)$/;

function looksLikeCurrencyToken(inner: string): boolean {
  const trimmed = inner.trim();
  if (!/^\d/.test(trimmed)) return false;
  if (/[\\^_{}=<>|()[\]±×÷·+\-*/]/.test(trimmed)) return false;
  return /\s/.test(trimmed) || /[\u4e00-\u9fff]/.test(trimmed);
}

function lineHasMathEquation(line: string): boolean {
  if (!line || URL_LIKE_RE.test(line)) return false;
  INLINE_MATH_SPAN_RE.lastIndex = 0;
  let m: RegExpExecArray | null;
  while ((m = INLINE_MATH_SPAN_RE.exec(line)) !== null) {
    const inner = (m[1] ?? m[2] ?? "").trim();
    if (!inner || looksLikeCurrencyToken(inner)) continue;
    // Reject accidental cross-prose currency spans like `$5, and two items = $`
    if (/^\d+(?:\.\d+)?\s*[,，.]/.test(inner) || /[\u4e00-\u9fff]{3,}/.test(inner)) {
      continue;
    }
    if (MATH_RELATION_OP_RE.test(inner)) return true;
  }
  // Bare ASCII equations only when the line has no stray currency `$digit`.
  if (!/\$\d/.test(line) && BARE_EQUATION_RE.test(line)) {
    return true;
  }
  return false;
}

function stripLatexLineComments(expr: string): string {
  return expr
    .split(/\r?\n/)
    .map((line) => line.replace(/(?<!\\)%.*$/, "").trim())
    .filter(Boolean)
    .join(" ");
}

function isBalancedMathExcerpt(text: string): boolean {
  if (
    (text.startsWith("$$") && text.endsWith("$$") && text.length > 4) ||
    (text.startsWith("$") && text.endsWith("$") && !text.startsWith("$$") && text.length > 2)
  ) {
    return true;
  }
  return false;
}

function normalizeOptionalLocator(
  locator: number | string | null | undefined,
): string | undefined {
  if (locator == null) return undefined;
  if (typeof locator === "number") {
    if (!Number.isFinite(locator) || locator < 1) return undefined;
    return String(Math.floor(locator));
  }
  const trimmed = String(locator).trim();
  if (!trimmed || /^0+$/.test(trimmed)) return undefined;
  return trimmed;
}

function cleanAnchorLine(raw: string): string {
  return raw
    .replace(/^\s*[-*#>•]+\s*/, "")
    .replace(/\*\*/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

export function extractDerivationAnchors(
  markdown: string,
  options?: { maxAnchors?: number; language?: string },
): StepBranchAnchor[] {
  const maxAnchors = Math.max(1, options?.maxAnchors ?? 6);
  const lang = options?.language?.toLowerCase().startsWith("en") ? "en" : "zh";
  const copy = COPY[lang];
  const raw = String(markdown || "").trim();
  if (!raw) return [];

  const stripped = raw.replace(FENCE_STRIP_RE, "\n");
  const anchors: StepBranchAnchor[] = [];
  const seenExcerpts = new Set<string>();
  const usedStepIndices = new Set<number>();

  const claimStepIndex = (preferred: number): number => {
    let candidate = Math.min(200, Math.max(1, Math.floor(preferred)));
    while (usedStepIndices.has(candidate) && candidate < 200) {
      candidate += 1;
    }
    usedStepIndices.add(candidate);
    return candidate;
  };

  const pushAnchor = (stepIndex: number, label: string, excerpt: string) => {
    if (anchors.length >= maxAnchors) return;
    const trimmedExcerpt = excerpt.trim();
    let cleanExcerpt = safeMathSlice(trimmedExcerpt, 320).trim();
    if (
      cleanExcerpt.length < 4 &&
      trimmedExcerpt.length <= 1200 &&
      isBalancedMathExcerpt(trimmedExcerpt)
    ) {
      cleanExcerpt = trimmedExcerpt;
    }
    if (cleanExcerpt.length < 4) return;
    const fp = cleanExcerpt.replace(/\s+/g, "").toLowerCase();
    if (seenExcerpts.has(fp)) return;
    seenExcerpts.add(fp);
    const assignedStep = claimStepIndex(stepIndex);
    const cleanLabel = safeMathSlice(label.trim(), 72).trim();
    const fallbackLabel = `${copy.stepPrefix}${assignedStep}${copy.stepSuffix}`;
    anchors.push({
      stepIndex: assignedStep,
      label: cleanLabel || fallbackLabel,
      excerpt: cleanExcerpt,
      anchorId: `step-${assignedStep}`,
    });
  };

  // 1. Extract explicit numbered / step-labeled lines first.
  const lines = stripped.split(/\r?\n/);
  const consumedLineIndices = new Set<number>();
  for (let lineIdx = 0; lineIdx < lines.length; lineIdx += 1) {
    if (anchors.length >= maxAnchors) break;
    const cleaned = cleanAnchorLine(lines[lineIdx] ?? "");
    if (cleaned.length < 6) continue;
    const match = cleaned.match(NUMBERED_STEP_RE);
    if (!match) continue;
    const numStr = match[1] || match[2] || match[3] || match[4];
    const circled = match[5];
    const body = (match[6] || "").trim();
    if (body.length < 4) continue;
    const stepNum =
      (numStr ? Number.parseInt(numStr, 10) : 0) ||
      (circled ? CIRCLED_INDEX_MAP[circled] ?? 0 : 0) ||
      anchors.length + 1;
    const shortBody = safeMathSlice(body, 42).trim();
    const stepTag = `${copy.stepPrefix}${stepNum}${copy.stepSuffix}`;
    const label = shortBody ? `${stepTag} · ${shortBody}` : stepTag;
    const beforeLen = anchors.length;
    pushAnchor(Math.min(200, Math.max(1, stepNum)), label, body);
    if (anchors.length > beforeLen) {
      consumedLineIndices.add(lineIdx);
    }
  }

  // 2. Extract display math equations (`$$...$$` or `\[...\]`) if room remains.
  if (anchors.length < maxAnchors) {
    let match: RegExpExecArray | null;
    DISPLAY_MATH_BLOCK_RE.lastIndex = 0;
    while ((match = DISPLAY_MATH_BLOCK_RE.exec(stripped)) !== null) {
      if (anchors.length >= maxAnchors) break;
      const expr = stripLatexLineComments(match[1] ?? match[2] ?? "");
      if (expr.length < 3) continue;
      const idx = anchors.length + 1;
      const wrapped = `$$${expr}$$`;
      pushAnchor(idx, `${copy.equationPrefix} ${idx}`, wrapped);
    }
  }

  // 3. Extract inline equation lines if fewer than 2 anchors were found.
  if (anchors.length < 2) {
    for (let lineIdx = 0; lineIdx < lines.length; lineIdx += 1) {
      if (anchors.length >= maxAnchors) break;
      if (consumedLineIndices.has(lineIdx)) continue;
      const cleaned = cleanAnchorLine(lines[lineIdx] ?? "");
      if (cleaned.length < 6 || cleaned.length > 260) continue;
      if (!lineHasMathEquation(cleaned)) continue;
      const idx = anchors.length + 1;
      const shortBody = safeMathSlice(cleaned, 40).trim();
      const stepTag = `${copy.stepPrefix}${idx}${copy.stepSuffix}`;
      pushAnchor(idx, shortBody ? `${stepTag} · ${shortBody}` : stepTag, cleaned);
    }
  }

  // 4. Extract conceptual section / bullet / multi-paragraph anchors when no math or numbered
  //    derivation anchors were found (keeps short single-paragraph prose strictly excluded).
  if (anchors.length === 0) {
    // 4a. Markdown headings (`##` / `###`) with substantive section bodies.
    const headingIndices: number[] = [];
    for (let i = 0; i < lines.length; i += 1) {
      if (CONCEPT_HEADING_RE.test(lines[i] ?? "")) {
        headingIndices.push(i);
      }
    }
    if (headingIndices.length >= 2) {
      for (let h = 0; h < headingIndices.length; h += 1) {
        if (anchors.length >= maxAnchors) break;
        const start = headingIndices[h];
        const end = h + 1 < headingIndices.length ? headingIndices[h + 1] : lines.length;
        const headingTitle = cleanAnchorLine(
          (lines[start] ?? "").replace(/^\s*#{1,4}\s+/, ""),
        );
        const sectionBody = lines
          .slice(start + 1, end)
          .map((l) => l.trim())
          .filter(Boolean)
          .join(" ");
        const excerpt = sectionBody ? `${headingTitle}：${sectionBody}` : headingTitle;
        if (excerpt.length < 18) continue;
        const idx = anchors.length + 1;
        const shortHeading = safeMathSlice(headingTitle, 38).trim();
        const tag = `${copy.sectionPrefix}${idx}`;
        pushAnchor(idx, shortHeading ? `${tag} · ${shortHeading}` : tag, excerpt);
      }
    }

    // 4b. Bulleted conceptual points (`- ...`, `* ...`, `• ...`).
    if (anchors.length === 0) {
      const bullets: string[] = [];
      for (const line of lines) {
        const match = line.match(CONCEPT_BULLET_RE);
        if (!match) continue;
        const body = cleanAnchorLine(match[1] ?? "");
        if (body.length >= 18) bullets.push(body);
      }
      if (bullets.length >= 2) {
        for (const body of bullets) {
          if (anchors.length >= maxAnchors) break;
          const idx = anchors.length + 1;
          const shortBody = safeMathSlice(body, 38).trim();
          const tag = `${copy.sectionPrefix}${idx}`;
          pushAnchor(idx, shortBody ? `${tag} · ${shortBody}` : tag, body);
        }
      }
    }

    // 4c. Long multi-paragraph conceptual prose separated by blank lines (>= 2 paragraphs, >= 200 chars).
    if (anchors.length === 0 && stripped.length >= 200) {
      const paragraphs = stripped
        .split(/\r?\n\s*\r?\n+/)
        .map((p) => cleanAnchorLine(p))
        .filter((p) => p.length >= 40);
      if (paragraphs.length >= 2) {
        for (const para of paragraphs) {
          if (anchors.length >= maxAnchors) break;
          const idx = anchors.length + 1;
          const shortPara = safeMathSlice(para, 38).trim();
          const tag = `${copy.paragraphPrefix}${idx}`;
          pushAnchor(idx, shortPara ? `${tag} · ${shortPara}` : tag, para);
        }
      }
    }
  }

  return anchors;
}

export function hasDerivationBranchableContent(markdown: string): boolean {
  const anchors = extractDerivationAnchors(markdown, { maxAnchors: 3 });
  if (anchors.length >= 2) return true;
  if (anchors.length === 1) {
    return (
      anchors[0].excerpt.startsWith("$$") ||
      lineHasMathEquation(anchors[0].excerpt)
    );
  }
  return false;
}

async function defaultSubmitBranch(
  payload: StepBranchRequestPayload,
  options?: { signal?: AbortSignal },
): Promise<StepBranchBtwResponse> {
  return requestJson<StepBranchBtwResponse>("/api/chat/btw", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal: options?.signal,
  });
}

export function StepBranchDrawer({
  open,
  onClose,
  sourceText,
  anchors: providedAnchors,
  initialStepIndex,
  initialAnchor,
  parentSessionId,
  materialId,
  locator,
  stepScaffoldSessionId,
  frameId,
  language,
  onSubmitBranch,
}: StepBranchDrawerProps) {
  const { i18n } = useTranslation();
  const titleId = useId();
  const anchorPanelId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const threadRef = useRef<HTMLDivElement>(null);
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const previousFocusRef = useRef<HTMLElement | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const { isComposingRef, onCompositionStart, onCompositionEnd } =
    useImeComposing();

  const resolvedLang: "zh" | "en" = (language || i18n.language || "zh")
    .toLowerCase()
    .startsWith("en")
    ? "en"
    : "zh";
  const copy = COPY[resolvedLang];

  const resolvedAnchors = useMemo<StepBranchAnchor[]>(() => {
    const base: StepBranchAnchor[] = [];
    if (providedAnchors && providedAnchors.length > 0) {
      for (const item of providedAnchors) {
        base.push(item);
      }
    } else if (sourceText?.trim()) {
      base.push(
        ...extractDerivationAnchors(sourceText, {
          maxAnchors: 6,
          language: resolvedLang,
        }),
      );
    }
    if (
      initialAnchor &&
      !base.some(
        (item) =>
          item.stepIndex === initialAnchor.stepIndex &&
          item.excerpt === initialAnchor.excerpt,
      )
    ) {
      base.unshift(initialAnchor);
    }
    if (base.length === 0 && sourceText?.trim()) {
      base.push({
        stepIndex: initialStepIndex && initialStepIndex >= 1 ? initialStepIndex : 1,
        label: copy.fallbackAnchorLabel,
        excerpt: safeMathSlice(sourceText.trim(), 320),
        anchorId: frameId || "step-1",
      });
    }
    return base;
  }, [
    copy.fallbackAnchorLabel,
    frameId,
    initialAnchor,
    initialStepIndex,
    providedAnchors,
    resolvedLang,
    sourceText,
  ]);

  const defaultSelectedIdx = useMemo(() => {
    if (initialAnchor) {
      const found = resolvedAnchors.findIndex(
        (a) =>
          a.stepIndex === initialAnchor.stepIndex &&
          a.label === initialAnchor.label,
      );
      if (found >= 0) return found;
    }
    if (initialStepIndex != null) {
      const found = resolvedAnchors.findIndex(
        (a) => a.stepIndex === initialStepIndex,
      );
      if (found >= 0) return found;
    }
    return 0;
  }, [initialAnchor, initialStepIndex, resolvedAnchors]);

  const [selectedAnchorPos, setSelectedAnchorPos] = useState(defaultSelectedIdx);
  const [exchanges, setExchanges] = useState<BranchExchange[]>([]);
  const [draft, setDraft] = useState("");
  const [loading, setLoading] = useState(false);
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const safeAnchorPos =
    resolvedAnchors.length > 0
      ? Math.min(Math.max(0, selectedAnchorPos), resolvedAnchors.length - 1)
      : 0;
  const activeAnchor: StepBranchAnchor | null =
    resolvedAnchors[safeAnchorPos] ?? null;

  useEffect(() => {
    if (!open) {
      abortRef.current?.abort();
      abortRef.current = null;
      isComposingRef.current = false;
      setLoading(false);
      setExchanges((prev) =>
        prev.filter((item) => item.response !== null || item.error !== null),
      );
      const prevEl = previousFocusRef.current;
      previousFocusRef.current = null;
      if (prevEl && prevEl.isConnected) {
        window.requestAnimationFrame(() => {
          prevEl.focus();
        });
      }
      return;
    }
    previousFocusRef.current =
      document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null;
    setSelectedAnchorPos(defaultSelectedIdx);
    window.requestAnimationFrame(() => {
      inputRef.current?.focus();
    });
  }, [defaultSelectedIdx, isComposingRef, open]);

  useEffect(() => {
    if (!open || exchanges.length === 0) return;
    const node = threadRef.current;
    if (node) {
      node.scrollTop = node.scrollHeight;
    }
  }, [exchanges, open]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
      const prevEl = previousFocusRef.current;
      previousFocusRef.current = null;
      if (prevEl && prevEl.isConnected) {
        window.requestAnimationFrame(() => {
          prevEl.focus();
        });
      }
    };
  }, []);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.defaultPrevented || isComposingRef.current || isImeComposing(event)) {
        return;
      }
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        event.stopImmediatePropagation();
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
  }, [isComposingRef, onClose, open]);

  const submitQuestion = useCallback(
    async (rawQuestion: string) => {
      const trimmed = rawQuestion.trim();
      if (!trimmed || loading) return;
      const boundedQuestion = trimmed.slice(0, 1000);

      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;

      const anchorStep = activeAnchor?.stepIndex ?? null;
      const anchorLabel = activeAnchor?.label ?? copy.fallbackAnchorLabel;
      const anchorExcerpt = activeAnchor?.excerpt?.trim().slice(0, 1500);
      const baseContext = sourceText?.trim() ?? "";
      const recentLocalHistory = exchanges
        .filter(
          (item) =>
            item.response !== null &&
            item.response.status === "ok" &&
            !item.response.spoiler_guarded &&
            item.response.answer.trim().length > 0,
        )
        .slice(-2)
        .map(
          (item) =>
            `[Branch Q] ${item.question.slice(0, 180)}\n[Branch A] ${item.response!.answer.trim().slice(0, 260)}`,
        )
        .join("\n");
      const combinedContext = recentLocalHistory
        ? `${baseContext.slice(0, Math.max(0, 2960 - recentLocalHistory.length))}\n\n${recentLocalHistory}`.trim()
        : baseContext.slice(0, 3000);
      const contextExcerpt = combinedContext ? combinedContext.slice(0, 3000) : undefined;
      const normalizedLocator = normalizeOptionalLocator(locator);

      const id = `branch-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
      setExchanges((prev) => [
        ...prev,
        {
          id,
          stepIndex: anchorStep,
          anchorLabel,
          question: boundedQuestion,
          response: null,
          error: null,
        },
      ]);
      setLoading(true);

      const payload: StepBranchRequestPayload = {
        question: boundedQuestion,
        ...(contextExcerpt ? { context_excerpt: contextExcerpt } : {}),
        ...(parentSessionId ? { parent_session_id: parentSessionId } : {}),
        ...(materialId ? { material_id: materialId } : {}),
        ...(normalizedLocator ? { locator: normalizedLocator } : {}),
        ...(stepScaffoldSessionId
          ? { step_scaffold_session_id: stepScaffoldSessionId }
          : {}),
        ...(frameId ? { frame_id: frameId } : {}),
        ...(anchorStep != null && anchorStep >= 1
          ? { step_index: Math.min(200, Math.floor(anchorStep)) }
          : {}),
        ...(anchorLabel ? { derivation_anchor: anchorLabel.slice(0, 240) } : {}),
        ...(anchorExcerpt ? { anchor_excerpt: anchorExcerpt } : {}),
        language: resolvedLang,
      };

      const transport = onSubmitBranch ?? defaultSubmitBranch;
      try {
        const res = await transport(payload, { signal: controller.signal });
        if (controller.signal.aborted) return;
        setExchanges((prev) =>
          prev.map((item) =>
            item.id === id ? { ...item, response: res, error: null } : item,
          ),
        );
      } catch (err) {
        if (
          controller.signal.aborted ||
          (err instanceof DOMException && err.name === "AbortError") ||
          (err instanceof Error && err.name === "AbortError")
        ) {
          return;
        }
        setExchanges((prev) =>
          prev.map((item) =>
            item.id === id ? { ...item, error: copy.errorFallback } : item,
          ),
        );
      } finally {
        if (abortRef.current === controller) {
          abortRef.current = null;
          setLoading(false);
        }
      }
    },
    [
      activeAnchor,
      copy.errorFallback,
      copy.fallbackAnchorLabel,
      exchanges,
      frameId,
      loading,
      locator,
      materialId,
      onSubmitBranch,
      parentSessionId,
      resolvedLang,
      sourceText,
      stepScaffoldSessionId,
    ],
  );

  if (!open) return null;

  const handleFormSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isComposingRef.current) return;
    if (loading || !draft.trim()) return;
    const q = draft;
    setDraft("");
    void submitQuestion(q);
  };

  const handleCopyPrompt = async (exchangeId: string, prompt: string) => {
    try {
      await copyText(prompt);
      setCopiedId(exchangeId);
      window.setTimeout(() => {
        setCopiedId((cur) => (cur === exchangeId ? null : cur));
      }, 2000);
    } catch {
      // Clipboard may be blocked in headless environments; ignore silently.
    }
  };

  const handleClearBranch = () => {
    abortRef.current?.abort();
    abortRef.current = null;
    setLoading(false);
    setExchanges([]);
  };

  const handleAnchorKeyDown = (
    event: ReactKeyboardEvent<HTMLButtonElement>,
    idx: number,
  ) => {
    const count = resolvedAnchors.length;
    if (count <= 1) return;
    let nextIdx: number | null = null;
    if (event.key === "ArrowRight") {
      nextIdx = (idx + 1) % count;
    } else if (event.key === "ArrowLeft") {
      nextIdx = (idx - 1 + count) % count;
    } else if (event.key === "Home") {
      nextIdx = 0;
    } else if (event.key === "End") {
      nextIdx = count - 1;
    }
    if (nextIdx !== null) {
      event.preventDefault();
      setSelectedAnchorPos(nextIdx);
      tabRefs.current[nextIdx]?.focus();
    }
  };

  const seenAnchorTestIds = new Set<string>();
  const anchorTestIds = resolvedAnchors.map((anchor, index) => {
    const baseId = `step-branch-anchor-${anchor.stepIndex}`;
    if (!seenAnchorTestIds.has(baseId)) {
      seenAnchorTestIds.add(baseId);
      return baseId;
    }
    const disambiguated = `${baseId}-${index}`;
    seenAnchorTestIds.add(disambiguated);
    return disambiguated;
  });

  const drawerNode = (
    <aside
      role="dialog"
      aria-modal="false"
      aria-labelledby={titleId}
      data-testid="step-branch-drawer"
      data-wb-interactive="true"
      className="fixed top-3 right-3 z-modal-popover flex max-h-[clamp(280px,calc(100dvh-12rem),520px)] min-h-0 w-[min(348px,calc(100vw-1.5rem))] flex-col overflow-hidden rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--popover)] text-[var(--popover-foreground)] shadow-[var(--shadow-raised)] transition-[opacity,transform] duration-medium ease-standard motion-reduce:transition-none sm:top-3.5 sm:right-4 lg:w-[min(360px,34vw)] xl:max-h-[clamp(320px,calc(100dvh-12rem),560px)] xl:w-[min(396px,32vw)]"
    >
      <header className="flex shrink-0 items-center justify-between gap-2 border-b border-[var(--border)] px-3.5 py-2">
        <div className="flex min-w-0 items-center gap-2">
          <GitBranch
            size={15}
            aria-hidden="true"
            className="shrink-0 text-[var(--primary)]"
          />
          <h2
            id={titleId}
            className="truncate text-[13.5px] font-semibold text-[var(--foreground)]"
          >
            {copy.title}
          </h2>
          <span className="shrink-0 rounded-full border border-[var(--border)] bg-[var(--secondary)] px-2 py-0.5 text-xs font-medium text-[var(--muted-foreground)]">
            {copy.zeroPollutionBadge}
          </span>
        </div>
        <div className="flex shrink-0 items-center gap-1.5">
          <kbd className="inline-block rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--secondary)] px-1.5 py-0.5 text-xs font-medium text-[var(--muted-foreground)]">
            {copy.escHint}
          </kbd>
          <button
            type="button"
            data-testid="step-branch-close-btn"
            aria-label={copy.closeAria}
            onClick={onClose}
            className="inline-flex min-h-[32px] min-w-[32px] items-center justify-center rounded-[var(--dt-radius-md)] text-[var(--muted-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:bg-[var(--secondary)] hover:text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>
      </header>

      {resolvedAnchors.length > 0 ? (
        <div className="shrink-0 space-y-1.5 border-b border-[var(--border)] bg-[var(--secondary)] px-3.5 py-2">
          <p className="text-xs font-medium text-[var(--muted-foreground)]">
            {copy.selectStepLabel}
          </p>
          <div
            data-testid="step-branch-anchor-list"
            role="tablist"
            aria-label={copy.selectStepLabel}
            className="flex max-h-[3.5rem] flex-wrap gap-1 overflow-y-auto overscroll-contain"
          >
            {resolvedAnchors.map((anchor, index) => {
              const selected = index === safeAnchorPos;
              const tabDomId = `${anchorPanelId}-tab-${index}`;
              return (
                <button
                  key={`${anchor.stepIndex}-${index}`}
                  ref={(el) => {
                    tabRefs.current[index] = el;
                  }}
                  id={tabDomId}
                  type="button"
                  role="tab"
                  aria-selected={selected}
                  aria-controls={anchorPanelId}
                  tabIndex={selected ? 0 : -1}
                  data-testid={anchorTestIds[index]}
                  onClick={() => setSelectedAnchorPos(index)}
                  onKeyDown={(e) => handleAnchorKeyDown(e, index)}
                  className={`inline-flex min-h-[26px] max-w-full items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium transition-colors duration-150 motion-reduce:transition-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] ${
                    selected
                      ? "border-[var(--primary)] bg-[var(--primary)] text-[var(--primary-foreground)]"
                      : "border-[var(--border)] bg-[var(--card)] text-[var(--foreground-secondary)] hover:border-[var(--primary)] hover:text-[var(--foreground)]"
                  }`}
                >
                  <span className="truncate">
                    <InlineMathText text={anchor.label} inlineDisplayMath />
                  </span>
                </button>
              );
            })}
          </div>
          {activeAnchor ? (
            <blockquote
              id={anchorPanelId}
              role="tabpanel"
              aria-labelledby={`${anchorPanelId}-tab-${safeAnchorPos}`}
              data-testid="step-branch-active-anchor"
              className="max-h-20 overflow-y-auto overscroll-contain rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-2.5 py-1.5 text-xs leading-relaxed text-[var(--foreground)]"
            >
              <span className="mb-0.5 block text-xs font-semibold text-[var(--primary)]">
                {copy.currentExcerptLabel}
              </span>
              <InlineMathText text={activeAnchor.excerpt} inlineDisplayMath />
            </blockquote>
          ) : null}
        </div>
      ) : null}

      <div
        ref={threadRef}
        data-testid="step-branch-thread"
        className="min-h-[72px] flex-1 space-y-2.5 overflow-y-auto overscroll-contain px-3.5 py-2.5"
      >
        {exchanges.length === 0 ? (
          <div className="space-y-3">
            <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">
              {copy.emptyGuide}
            </p>
            <div className="flex flex-wrap gap-1.5">
              {copy.quickStarters.map((starter, idx) => (
                <button
                  key={starter}
                  type="button"
                  data-testid={`step-branch-quick-${idx}`}
                  disabled={loading}
                  onClick={() => void submitQuestion(starter)}
                  className="inline-flex min-h-[30px] items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--card)] px-3 py-1 text-xs font-medium text-[var(--foreground-secondary)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:bg-[var(--accent)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:opacity-50"
                >
                  <Sparkles
                    size={12}
                    aria-hidden="true"
                    className="shrink-0 text-[var(--primary)]"
                  />
                  <span>{starter}</span>
                </button>
              ))}
            </div>
          </div>
        ) : (
          exchanges.map((item) => (
            <article
              key={item.id}
              data-testid="step-branch-exchange"
              className="space-y-2 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--card)] p-3"
            >
              <div className="flex flex-wrap items-center gap-1.5 text-xs font-semibold text-[var(--foreground)]">
                {item.stepIndex != null ? (
                  <span className="rounded-full bg-[var(--accent)] px-2 py-0.5 text-xs font-semibold text-[var(--accent-foreground)]">
                    {`${copy.stepPrefix}${item.stepIndex}${copy.stepSuffix}`}
                  </span>
                ) : null}
                <span className="min-w-0 flex-1 break-words">
                  <InlineMathText text={item.question} inlineDisplayMath />
                </span>
              </div>

              {item.response == null && item.error == null ? (
                <div className="flex items-center gap-2 text-xs text-[var(--muted-foreground)]">
                  <Loader2
                    size={13}
                    aria-hidden="true"
                    className="animate-spin motion-reduce:animate-none"
                  />
                  <span>{copy.thinkingLabel}</span>
                </div>
              ) : null}

              {item.error ? (
                <div
                  role="alert"
                  className="flex items-start gap-2 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-destructive/10 px-2.5 py-2 text-xs text-danger-text"
                >
                  <AlertCircle size={14} aria-hidden="true" className="mt-0.5 shrink-0" />
                  <span>{item.error}</span>
                </div>
              ) : null}

              {item.response?.spoiler_guarded ? (
                <div
                  data-testid="step-branch-spoiler-banner"
                  className="flex items-start gap-2 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-warning-surface px-2.5 py-2 text-xs text-warning-foreground"
                >
                  <ShieldAlert size={14} aria-hidden="true" className="mt-0.5 shrink-0" />
                  <span>{item.response.spoiler_notice}</span>
                </div>
              ) : null}

              {item.response?.answer ? (
                <div
                  data-testid="step-branch-answer"
                  className="text-[13.5px] leading-relaxed text-[var(--foreground)]"
                >
                  <Markdown content={item.response.answer} enableMath />
                </div>
              ) : null}

              {item.response?.copyable_prompt ? (
                <div
                  data-testid="step-branch-fallback-box"
                  className="space-y-2 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--secondary)] p-2.5 text-xs"
                >
                  <pre className="max-h-28 overflow-y-auto whitespace-pre-wrap break-words font-mono text-xs text-[var(--foreground-secondary)]">
                    {item.response.copyable_prompt}
                  </pre>
                  <button
                    type="button"
                    data-testid="step-branch-copy-prompt"
                    onClick={() =>
                      void handleCopyPrompt(item.id, item.response!.copyable_prompt)
                    }
                    className="inline-flex min-h-[30px] items-center gap-1.5 rounded-[var(--dt-radius-sm)] border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-xs font-medium text-[var(--foreground)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
                  >
                    {copiedId === item.id ? (
                      <Check size={12} aria-hidden="true" />
                    ) : (
                      <Copy size={12} aria-hidden="true" />
                    )}
                    <span>
                      {copiedId === item.id
                        ? copy.copiedLabel
                        : copy.copyPromptLabel}
                    </span>
                  </button>
                </div>
              ) : null}
            </article>
          ))
        )}
      </div>

      <footer
        data-testid="step-branch-footer"
        className="shrink-0 space-y-1.5 border-t border-[var(--border)] px-3.5 py-2.5"
      >
        <form onSubmit={handleFormSubmit} className="flex items-center gap-2">
          <input
            ref={inputRef}
            type="text"
            data-testid="step-branch-input"
            maxLength={1000}
            value={draft}
            aria-label={copy.inputAria}
            placeholder={copy.inputPlaceholder}
            onChange={(e) => setDraft(e.target.value)}
            onCompositionStart={onCompositionStart}
            onCompositionEnd={onCompositionEnd}
            onKeyDown={(event) => {
              if (
                (event.key === "Enter" || event.key === "Process") &&
                (isComposingRef.current || isImeComposing(event))
              ) {
                event.preventDefault();
              }
            }}
            className="min-h-[36px] min-w-0 flex-1 rounded-[var(--dt-radius-md)] border border-[var(--input)] bg-[var(--background)] px-2.5 text-[13px] text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
          />
          <button
            type="submit"
            data-testid="step-branch-submit-btn"
            aria-label={copy.submitAria}
            disabled={loading || !draft.trim()}
            className="inline-flex min-h-[36px] shrink-0 items-center gap-1.5 rounded-[var(--dt-radius-md)] bg-[var(--primary)] px-3 text-xs font-semibold text-[var(--primary-foreground)] transition-opacity duration-150 motion-reduce:transition-none hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:opacity-50"
          >
            {loading ? (
              <Loader2
                size={13}
                aria-hidden="true"
                className="animate-spin motion-reduce:animate-none"
              />
            ) : (
              <Send size={13} aria-hidden="true" />
            )}
            <span>{copy.submitLabel}</span>
          </button>
        </form>

        <div className="flex items-center justify-between gap-2">
          {exchanges.length > 0 ? (
            <button
              type="button"
              data-testid="step-branch-clear-btn"
              onClick={handleClearBranch}
              className="text-xs font-medium text-[var(--muted-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:text-[var(--foreground)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
            >
              {copy.clearBranchLabel}
            </button>
          ) : (
            <span />
          )}
          <button
            type="button"
            data-testid="step-branch-return-btn"
            onClick={onClose}
            className="text-xs font-medium text-[var(--primary)] transition-colors duration-150 motion-reduce:transition-none hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
          >
            {copy.returnMainLabel}
          </button>
        </div>
      </footer>
    </aside>
  );

  if (typeof document !== "undefined") {
    return createPortal(drawerNode, document.body);
  }
  return drawerNode;
}

export default StepBranchDrawer;
