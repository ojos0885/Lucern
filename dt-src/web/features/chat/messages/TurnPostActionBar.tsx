"use client";

import dynamic from "next/dynamic";
import { useMemo, useState } from "react";
import { BookOpen, Compass, GitBranch, Layers, Lightbulb, Scale, Sparkles } from "lucide-react";
import { useTranslation } from "react-i18next";
import type {
  StepBranchAnchor,
  StepBranchDrawerProps,
} from "@/components/learning/StepBranchDrawer";
import type {
  PedagogyTurnClientConfig,
  TurnPedagogyMeta,
} from "@/contracts/generated/turn-protocol";
import { AnalogyFeedbackStrip } from "@/features/pedagogy/components/AnalogyFeedbackStrip";
import { splitStepwiseBlocks } from "@/features/pedagogy/model/paragraph-fold";
import { updateAccountLearningProfile } from "@/features/pedagogy/store/cognitive-profile-store";
import { extractInteractivePrompt } from "@/lib/chat-interactive-choices";
import { parseTeachingMicrocards } from "@/lib/teaching-microcards";
import Tooltip from "@/shared/ui/Tooltip";
import { StepwiseDisclosureCard } from "./StepwiseDisclosureCard";
import {
  TurnMicroCheckBar,
  shouldShowTurnPedagogyBar,
} from "./TurnMicroCheckBar";

const PaceSuggestUpdateAlert = dynamic(
  () =>
    import("@/features/pedagogy/components/PaceSuggestUpdateAlert").then(
      (m) => m.PaceSuggestUpdateAlert,
    ),
  { ssr: false },
);

const StepBranchDrawer = dynamic(
  () =>
    import("@/components/learning/StepBranchDrawer").then(
      (m) => m.StepBranchDrawer,
    ),
  { ssr: false },
);

const STEP_BRANCH_COPY = {
  zh: {
    groupAria: "推导步骤与概念支线追问",
    triggerLabel: "按步追问",
    historicalTriggerLabel: "回溯追问",
    triggerHint: "选定某一步、公式或概念段落开侧边支线，不污染主对话",
    stepwiseLabel: "分步展开",
    stepwiseCloseLabel: "收起分步",
    stepwiseHint: "本地逐级展开每一步，不消耗模型额度",
  },
  en: {
    groupAria: "Step and section branch side question",
    triggerLabel: "Branch a step",
    historicalTriggerLabel: "Branch this reply",
    triggerHint: "Ask about a step, equation, or concept section in a local side drawer",
    stepwiseLabel: "Step-by-step",
    stepwiseCloseLabel: "Hide steps",
    stepwiseHint: "Reveal derivation steps progressively on device without extra API calls",
  },
} as const;

const DERIVATION_STEP_LINE_RE =
  /^\s*(?:第\s*[1-9]\d?\s*步|Step\s*[1-9]\d?|[1-9]\d?(?:\.(?!\d)\s+|[、)）]\s*)|[（(][1-9]\d?[)）]|[①②③④⑤⑥])\s*[:：\-—]?\s*\S/i;
const DERIVATION_DISPLAY_MATH_RE = /\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]/;
const DERIVATION_INLINE_MATH_RE =
  /(?<!\\)\$(?!\s)((?:\\.|[^$\\\n])+?)(?<!\s)\$|\\\(([\s\S]+?)\\\)/g;
const DERIVATION_OP_RE = /(?:=|\\Rightarrow|\\implies|\\to|\\le|\\ge)/;
const CONCEPT_HEADING_LINE_RE = /^\s*#{1,4}\s+\S/;
const CONCEPT_BULLET_LINE_RE = /^\s*[-*•]\s+\S.{16,}/;

function hasStepBranchableDerivation(text: string): boolean {
  const clean = text.trim();
  if (!clean) return false;
  if (DERIVATION_DISPLAY_MATH_RE.test(clean)) return true;
  DERIVATION_INLINE_MATH_RE.lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = DERIVATION_INLINE_MATH_RE.exec(clean)) !== null) {
    const inner = (match[1] ?? match[2] ?? "").trim();
    if (
      !inner ||
      /^\d+(?:\.\d+)?\s*[,，.]/.test(inner) ||
      /[\u4e00-\u9fff]{3,}/.test(inner)
    ) {
      continue;
    }
    if (DERIVATION_OP_RE.test(inner)) return true;
  }
  const lines = clean.split(/\r?\n/);
  let stepLines = 0;
  let headingLines = 0;
  let bulletLines = 0;
  for (const line of lines) {
    if (DERIVATION_STEP_LINE_RE.test(line)) {
      stepLines += 1;
      if (stepLines >= 2) return true;
    }
    if (CONCEPT_HEADING_LINE_RE.test(line)) {
      headingLines += 1;
      if (headingLines >= 2) return true;
    }
    if (CONCEPT_BULLET_LINE_RE.test(line)) {
      bulletLines += 1;
      if (bulletLines >= 2) return true;
    }
  }
  // Unlock long multi-paragraph conceptual answers (>= 2 substantive paragraphs, >= 200 chars).
  if (clean.length >= 200) {
    const paragraphs = clean
      .split(/\r?\n\s*\r?\n+/)
      .map((p) => p.trim())
      .filter((p) => p.length >= 40);
    if (paragraphs.length >= 2) return true;
  }
  return false;
}

export type ExplanationMove =
  | "plain_analogy"
  | "counterexample"
  | "why_invent"
  | "strict_textbook";

export type PedagogyTurnWithExplanationMove = PedagogyTurnClientConfig & {
  explanation_move?: ExplanationMove | null;
};

export interface TurnPedagogyActionPayload {
  prompt: string;
  pedagogyTurn: PedagogyTurnWithExplanationMove;
}

export interface TurnPostActionBarProps {
  userPrompt?: string;
  assistantAnswer: string;
  sessionId?: string | null;
  turnId?: string;
  materialId?: string;
  materialTitle?: string;
  materialKind?: "general" | "paper";
  locator?: number;
  language?: string;
  capability?: string;
  isLastAssistant?: boolean;
  compactActions?: boolean;
  hasInlineCards?: boolean;
  hasMasteryQuestion?: boolean;
  turnPedagogyMeta?: TurnPedagogyMeta | null;
  onSendFollowup?: (prompt: string) => void;
  onPedagogyAction?: (action: TurnPedagogyActionPayload) => void;
  onPrefillComposer?: (text: string) => void;
  stepBranchAnchors?: readonly StepBranchAnchor[];
  stepScaffoldSessionId?: string | null;
  onSubmitStepBranch?: StepBranchDrawerProps["onSubmitBranch"];
}

const MIN_SUBSTANTIVE_LENGTH = 120;
const MIN_ADAPTIVE_CAPSULE_LENGTH = 60;
const LUCERN_CARD_FENCE_STRIP_RE = /```lucern-card[ \t]*\r?\n[\s\S]*?(?:\r?\n?```|$)/gi;

function stripMicrocardFences(markdown: string): string {
  if (!markdown || !/```lucern-card/i.test(markdown)) return markdown;
  return markdown.replace(LUCERN_CARD_FENCE_STRIP_RE, "").trim();
}

export function TurnPostActionBar({
  userPrompt,
  assistantAnswer,
  sessionId,
  turnId,
  materialId,
  materialTitle,
  materialKind,
  locator,
  language,
  capability,
  isLastAssistant = false,
  compactActions = false,
  hasInlineCards = false,
  hasMasteryQuestion = false,
  turnPedagogyMeta,
  onSendFollowup,
  onPedagogyAction,
  onPrefillComposer,
  stepBranchAnchors,
  stepScaffoldSessionId,
  onSubmitStepBranch,
}: TurnPostActionBarProps) {
  const { t, i18n } = useTranslation();
  const [branchOpen, setBranchOpen] = useState(false);
  const [branchInitialStepIndex, setBranchInitialStepIndex] = useState<number | null>(
    null,
  );
  const [stepwiseOpen, setStepwiseOpen] = useState(false);
  const cleanAnswer = (assistantAnswer || "").trim();
  const proseAnswer = useMemo(
    () => stripMicrocardFences(cleanAnswer),
    [cleanAnswer],
  );
  const hasInteractiveMicrocard = useMemo(() => {
    if (!cleanAnswer || !/```lucern-card/i.test(cleanAnswer)) return false;
    return parseTeachingMicrocards(cleanAnswer).some(
      (seg) =>
        seg.kind === "microcard" &&
        (seg.card.type === "quick_check" || seg.card.type === "stop_think"),
    );
  }, [cleanAnswer]);
  const hasInteractiveChoices = useMemo(
    () => extractInteractivePrompt(proseAnswer) !== null,
    [proseAnswer],
  );
  const branchLang: "zh" | "en" = (language || i18n.language || "zh")
    .toLowerCase()
    .startsWith("en")
    ? "en"
    : "zh";
  const guided = /拆题|拆解.{0,16}题|起手式|易错点|break down|work through|walk me through|guide me through/i.test(userPrompt ?? "");
  const stepwise = useMemo(
    () => splitStepwiseBlocks(proseAnswer, { language: branchLang, guided }),
    [proseAnswer, branchLang, guided],
  );
  const offerKey = `${turnId ?? ""}:${turnPedagogyMeta?.pace_delta ?? ""}:${turnPedagogyMeta?.suggested_direction ?? ""}`;
  const [prevOfferKey, setPrevOfferKey] = useState(offerKey);
  const [offerDismissed, setOfferDismissed] = useState(false);
  if (prevOfferKey !== offerKey) {
    setPrevOfferKey(offerKey);
    setOfferDismissed(false);
  }
  const branchTurnKey = turnId ?? "";
  const [prevBranchTurnKey, setPrevBranchTurnKey] = useState(branchTurnKey);
  if (prevBranchTurnKey !== branchTurnKey) {
    setPrevBranchTurnKey(branchTurnKey);
    setBranchOpen(false);
    setBranchInitialStepIndex(null);
    setStepwiseOpen(false);
  }

  // Yield completely when interactive cards or choice bars already own the turn's next action.
  if (hasInlineCards || hasInteractiveChoices || capability === "quiz") {
    return null;
  }

  const dispatchAction = (
    prompt: string,
    pedagogyTurn: PedagogyTurnWithExplanationMove,
  ) => {
    if (onPedagogyAction) {
      onPedagogyAction({ prompt, pedagogyTurn });
    } else {
      onSendFollowup?.(prompt);
    }
  };

  const hasActionHandler = Boolean(onPedagogyAction || onSendFollowup);
  const branchCopy = STEP_BRANCH_COPY[branchLang];

  // Unlocked for both the latest turn AND historical assistant turns (derivations + long conceptual sections).
  const allowStudyTools =
    !compactActions &&
    !hasMasteryQuestion &&
    capability !== "mastery_path" &&
    capability !== "video_lesson" &&
    turnPedagogyMeta?.stage !== "feynman_invite" &&
    turnPedagogyMeta?.one_bite_has_more !== true;
  const canBranch = allowStudyTools && !turnPedagogyMeta?.suppress_followup_suggestions &&
    ((stepBranchAnchors != null && stepBranchAnchors.length > 0) ||
      hasStepBranchableDerivation(proseAnswer));
  const showStepBranchEntry = canBranch || (allowStudyTools && guided && stepwise.shouldDiscloseStepwise);

  const renderStepBranchEntry = (hasSiblingBar: boolean) => {
    if (!showStepBranchEntry) return null;
    const triggerLabel = isLastAssistant
      ? branchCopy.triggerLabel
      : branchCopy.historicalTriggerLabel;
    const pillToneClass = isLastAssistant
      ? "border-transparent bg-transparent text-[var(--muted-foreground)]"
      : "border-transparent bg-transparent text-[var(--muted-foreground)]";
    return (
      <>
        <div
          data-study-actions=""
          data-testid="step-branch-entry-bar"
          data-historical={isLastAssistant ? undefined : "true"}
          role="group"
          aria-label={branchCopy.groupAria}
          className={
            hasSiblingBar
              ? "mt-1.5 flex flex-wrap items-center gap-1.5"
              : "mt-2.5 flex flex-wrap items-center gap-1.5"
          }
        >
          {canBranch && (
            <Tooltip
              label={triggerLabel}
              description={branchCopy.triggerHint}
              side="top"
            >
              <button
                type="button"
                data-testid="step-branch-trigger"
                aria-expanded={branchOpen}
                onClick={() => {
                  setBranchInitialStepIndex(null);
                  setBranchOpen(true);
                }}
                className={`inline-flex min-h-7 min-w-0 items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:bg-[var(--accent)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] ${pillToneClass}`}
              >
                <GitBranch
                  size={12.5}
                  aria-hidden="true"
                  className="shrink-0 text-[var(--primary)]"
                />
                <span className="break-words">{triggerLabel}</span>
              </button>
            </Tooltip>
          )}
          {stepwise.shouldDiscloseStepwise ? (
            <Tooltip
              label={
                stepwiseOpen
                  ? branchCopy.stepwiseCloseLabel
                  : branchCopy.stepwiseLabel
              }
              description={branchCopy.stepwiseHint}
              side="top"
            >
              <button
                type="button"
                data-testid="stepwise-disclosure-trigger"
                aria-expanded={stepwiseOpen}
                onClick={() => setStepwiseOpen((prev) => !prev)}
                className={`inline-flex min-h-7 min-w-0 items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:bg-[var(--accent)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] ${pillToneClass}`}
              >
                <Layers
                  size={12.5}
                  aria-hidden="true"
                  className="shrink-0 text-[var(--primary)]"
                />
                <span className="break-words">
                  {stepwiseOpen
                    ? branchCopy.stepwiseCloseLabel
                    : branchCopy.stepwiseLabel}
                </span>
              </button>
            </Tooltip>
          ) : null}
        </div>
        {stepwiseOpen && stepwise.shouldDiscloseStepwise ? (
          <StepwiseDisclosureCard
            steps={stepwise.steps}
            language={branchLang}
            onClose={() => setStepwiseOpen(false)}
            onBranchStep={canBranch ? (stepIdx) => {
              setBranchInitialStepIndex(stepIdx);
              setBranchOpen(true);
            } : undefined}
          />
        ) : null}
        {branchOpen && canBranch ? (
          <StepBranchDrawer
            open={branchOpen}
            onClose={() => {
              setBranchOpen(false);
              setBranchInitialStepIndex(null);
            }}
            sourceText={proseAnswer}
            anchors={stepBranchAnchors}
            initialStepIndex={branchInitialStepIndex}
            parentSessionId={sessionId}
            materialId={materialId}
            locator={locator && locator > 0 ? locator : undefined}
            stepScaffoldSessionId={stepScaffoldSessionId}
            language={branchLang}
            onSubmitBranch={onSubmitStepBranch}
          />
        ) : null}
      </>
    );
  };

  const showAdaptiveCapsules =
    isLastAssistant &&
    hasActionHandler &&
    !compactActions &&
    proseAnswer.length >= MIN_ADAPTIVE_CAPSULE_LENGTH &&
    proseAnswer.length < MIN_SUBSTANTIVE_LENGTH &&
    capability !== "mastery_path" &&
    capability !== "video_lesson" &&
    !hasMasteryQuestion &&
    turnPedagogyMeta?.stage !== "feynman_invite" &&
    turnPedagogyMeta?.one_bite_has_more !== true;

  const renderAdaptiveCapsules = (hasSiblingMainBar: boolean) => {
    if (!showAdaptiveCapsules) return null;
    const paceDelta = turnPedagogyMeta?.pace_delta ?? 0;
    const capsules = [
      {
        id: "simpler" as const,
        label: t("Explain more simply"),
        prompt: t("cognitive.paceSimplerPrompt"),
        pedagogyTurn:
          paceDelta > -2
            ? ({ pace_delta_step: -1 } as PedagogyTurnWithExplanationMove)
            : ({ explanation_move: "plain_analogy" } as PedagogyTurnWithExplanationMove),
        icon: Lightbulb,
      },
      {
        id: "deeper" as const,
        label: t("Go deeper"),
        prompt: t(
          "Please go one step deeper into the underlying mechanism, boundary conditions, and common pitfalls.",
        ),
        pedagogyTurn: {} as PedagogyTurnWithExplanationMove,
        icon: Compass,
      },
      {
        id: "analogy" as const,
        label: t("cognitive.lensAnalogyBtn"),
        prompt: t("cognitive.lensAnalogyPrompt"),
        pedagogyTurn: {
          cognitive_lens: "analogy",
          explanation_move: "plain_analogy",
          lens_selection_excerpt: proseAnswer.slice(0, 1200),
        } as PedagogyTurnWithExplanationMove,
        icon: Sparkles,
      },
    ];
    return (
      <div
        data-study-actions=""
        data-testid="adaptive-followup-capsules"
        role="group"
        aria-label={t("Guided learning actions")}
        className={
          hasSiblingMainBar
            ? "mt-1.5 flex flex-wrap items-center gap-1.5"
            : "mt-2.5 flex flex-wrap items-center gap-1.5"
        }
      >
        {capsules.map(({ id, label, prompt, pedagogyTurn, icon: Icon }) => (
          <button
            key={id}
            type="button"
            data-testid={`adaptive-capsule-${id}`}
            onClick={() => dispatchAction(prompt, pedagogyTurn)}
            className="inline-flex min-h-7 min-w-0 items-center gap-1.5 rounded-full border border-transparent bg-transparent px-2.5 py-1 text-xs font-medium text-[var(--muted-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--border)] hover:bg-[var(--card)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
          >
            <Icon
              size={12.5}
              aria-hidden="true"
              className="shrink-0 text-[var(--primary)]"
            />
            <span className="break-words">{label}</span>
          </button>
        ))}
      </div>
    );
  };

  const showRefinementChips =
    isLastAssistant &&
    hasActionHandler &&
    !compactActions &&
    proseAnswer.length >= MIN_SUBSTANTIVE_LENGTH &&
    capability !== "mastery_path" &&
    capability !== "video_lesson" &&
    !hasMasteryQuestion &&
    turnPedagogyMeta?.stage !== "feynman_invite" &&
    turnPedagogyMeta?.one_bite_has_more !== true;

  const renderRefinementBar = (hasSiblingMainBar: boolean) => {
    if (!showRefinementChips) return null;
    const chips = [
      {
        move: "plain_analogy" as const,
        label: t("phase4_ui.chips.plainAnalogy", {
          defaultValue: "再说人话一点",
        }),
        prompt: t("phase4_ui.chips.plainAnalogyPrompt", {
          defaultValue:
            "请换用更直观的大白话和生活小例子再讲一遍，同时注明这个类比在什么边界处会失效。",
        }),
        icon: Lightbulb,
      },
      {
        move: "counterexample" as const,
        label: t("phase4_ui.chips.counterexample", {
          defaultValue: "举个反例",
        }),
        prompt: t("phase4_ui.chips.counterexamplePrompt", {
          defaultValue:
            "请给出一个只差一个条件的正例与临界反例对比，帮我辨析这个结论成立的必要边界。",
        }),
        icon: Scale,
      },
      {
        move: "why_invent" as const,
        label: t("phase4_ui.chips.whyInvent", {
          defaultValue: "为什么要发明它",
        }),
        prompt: t("phase4_ui.chips.whyInventPrompt", {
          defaultValue:
            "请从发明者视角讲讲：以前的方法会遇到什么卡壳，才逼出了这个定义或工具？",
        }),
        icon: Compass,
      },
      {
        move: "strict_textbook" as const,
        label: t("phase4_ui.chips.strictTextbook", {
          defaultValue: "教材原文严谨版",
        }),
        prompt: t("phase4_ui.chips.strictTextbookPrompt", {
          defaultValue:
            "请去掉通俗类比，仅按教材严谨定义、前提条件、核心公式与页码依据给出简明推导。",
        }),
        icon: BookOpen,
      },
    ];
    return (
      <div
        data-study-actions=""
        data-testid="explanation-refinement-bar"
        role="group"
        aria-label={t("phase4_ui.chips.groupLabel", {
          defaultValue: "讲解微调",
        })}
        className={
          hasSiblingMainBar
            ? "mt-1.5 flex flex-wrap items-center gap-1.5"
            : "mt-2.5 flex flex-wrap items-center gap-1.5"
        }
      >
        {chips.map(({ move, label, prompt, icon: Icon }) => (
          <button
            key={move}
            type="button"
            data-testid={`explanation-chip-${move}`}
            onClick={() => dispatchAction(prompt, { explanation_move: move })}
            className="inline-flex min-h-7 min-w-0 items-center gap-1.5 rounded-full border border-transparent bg-transparent px-2.5 py-1 text-xs font-medium text-[var(--muted-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--border)] hover:bg-[var(--card)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
          >
            <Icon
              size={12.5}
              aria-hidden="true"
              className="shrink-0 text-[var(--primary)]"
            />
            <span className="break-words">{label}</span>
          </button>
        ))}
      </div>
    );
  };

  // Strict C4 mutually exclusive single-row slots when turnPedagogyMeta is provided.
  if (turnPedagogyMeta != null) {
    if (turnPedagogyMeta.stage === "feynman_invite") {
      if (!isLastAssistant || !cleanAnswer || !hasActionHandler) {
        return null;
      }
      const cleanOriginPrompt = String(userPrompt || "")
        .replace(/\s+/g, " ")
        .trim();
      const skipDirectPrompt = cleanOriginPrompt
        ? t("cognitive.feynmanSkipDirectAnchoredPrompt", {
            topic:
              cleanOriginPrompt.length > 120
                ? `${cleanOriginPrompt.slice(0, 120)}…`
                : cleanOriginPrompt,
          })
        : t("cognitive.feynmanSkipDirectPrompt");
      return (
        <div
          data-study-actions=""
          data-testid="turn-post-action-bar"
          className="mt-2.5"
        >
          <div
            data-testid="feynman-invite-bar"
            role="group"
            aria-label={t("cognitive.feynmanBarAria")}
            className="inline-flex min-w-0 items-center gap-1.5"
          >
            <button
              type="button"
              data-testid="feynman-skip-direct-btn"
              onClick={() =>
                dispatchAction(skipDirectPrompt, {
                  feynman_action: "skip_direct",
                })
              }
              className="inline-flex min-h-7 min-w-0 items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--card)] px-3 py-1 text-xs font-medium text-[var(--foreground-secondary)] transition-colors hover:border-[var(--primary)] hover:bg-[var(--accent)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
            >
              <span>{t("cognitive.feynmanSkipDirectBtn")}</span>
            </button>
          </div>
        </div>
      );
    }

    if (
    turnPedagogyMeta.one_bite_has_more === true &&
    (turnPedagogyMeta.one_bite_step_index ?? 0) < 12
  ) {
      if (!isLastAssistant || !cleanAnswer || !hasActionHandler) {
        return null;
      }
      const nextStepIndex = (turnPedagogyMeta.one_bite_step_index ?? 0) + 1;
      const continuePrompt =
        turnPedagogyMeta.next_bite_label?.trim() ||
        t("cognitive.oneBiteContinuePrompt");
      return (
        <div
          data-study-actions=""
          data-testid="turn-post-action-bar"
          className="mt-2.5"
        >
          <div
            data-testid="one-bite-action-bar"
            role="group"
            aria-label={t("cognitive.oneBiteBarAria")}
            className="inline-flex min-w-0 flex-wrap items-center gap-1.5"
          >
            <button
              type="button"
              data-testid="one-bite-continue-btn"
              onClick={() =>
                dispatchAction(continuePrompt, {
                  one_bite_action: "continue",
                  one_bite_step_index: nextStepIndex,
                })
              }
              className="inline-flex min-h-7 min-w-0 items-center gap-1.5 rounded-full border border-[var(--primary)] bg-[var(--accent)] px-3 py-1 text-xs font-medium text-[var(--accent-foreground)] transition-colors hover:bg-[var(--primary)] hover:text-[var(--primary-foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
            >
              <span>{t("cognitive.oneBiteContinueBtn")}</span>
            </button>
            <button
              type="button"
              data-testid="one-bite-expand-all-btn"
              onClick={() =>
                dispatchAction(t("cognitive.oneBiteExpandAllPrompt"), {
                  one_bite_action: "expand_all",
                })
              }
              className="inline-flex min-h-7 min-w-0 items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--card)] px-3 py-1 text-xs font-medium text-[var(--muted-foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
            >
              <span>{t("cognitive.oneBiteExpandAllBtn")}</span>
            </button>
          </div>
        </div>
      );
    }

    // Guided steps above retain their required controls. Respect an explicit
    // stopping point on both new and restored answers without hiding copy,
    // citations, feedback or the composer.
    // Progressive reading is local. No follow-up prompts or branch actions
    // should be offered when the learner has asked to stop at a hint.
    if (turnPedagogyMeta.suppress_followup_suggestions) return renderStepBranchEntry(false);

    const showMicroCheck =
      !compactActions &&
      !hasInteractiveMicrocard &&
      shouldShowTurnPedagogyBar(userPrompt, proseAnswer) &&
      (capability !== "mastery_path" || !hasMasteryQuestion);

    const showPaceControls =
      isLastAssistant &&
      hasActionHandler &&
      proseAnswer.length >= MIN_SUBSTANTIVE_LENGTH &&
      capability !== "mastery_path" &&
      capability !== "video_lesson";

    const showMainBar = showMicroCheck || showPaceControls;
    const showAnalogyFeedback =
      isLastAssistant &&
      hasActionHandler &&
      !compactActions &&
      Boolean(turnPedagogyMeta.analogy_bridge_enabled) &&
      capability !== "mastery_path" &&
      capability !== "video_lesson" &&
      !hasMasteryQuestion;

    if (
      !showMainBar &&
      !showRefinementChips &&
      !showAdaptiveCapsules &&
      !showStepBranchEntry &&
      !showAnalogyFeedback
    ) {
      return null;
    }

    const paceDelta = turnPedagogyMeta.pace_delta ?? 0;
    const simplerDisabled = paceDelta <= -2;
    const tighterDisabled = paceDelta >= 2;

    const paceControls = showPaceControls ? (
      <div
        data-testid="guided-followup-bar"
        role="group"
        aria-label={t("cognitive.paceBarAria")}
        className="inline-flex min-w-0 flex-wrap items-center gap-1.5"
      >
        <Tooltip
          label={t("cognitive.paceSimpler")}
          description={t("cognitive.paceSimplerDesc")}
          side="top"
        >
          <button
            type="button"
            data-testid="pace-simpler-btn"
            aria-disabled={simplerDisabled ? "true" : undefined}
            onClick={() => {
              if (simplerDisabled) return;
              dispatchAction(t("cognitive.paceSimplerPrompt"), {
                pace_delta_step: -1,
              });
            }}
            className={`inline-flex min-h-7 min-w-0 items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-xs font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] ${
              simplerDisabled
                ? "cursor-not-allowed text-[var(--muted-foreground)] opacity-50"
                : "text-[var(--muted-foreground)] hover:border-[var(--primary)] hover:bg-[var(--accent)] hover:text-[var(--foreground)]"
            }`}
          >
            <span className="break-words">{t("cognitive.paceSimpler")}</span>
          </button>
        </Tooltip>
        <Tooltip
          label={t("cognitive.paceTighter")}
          description={t("cognitive.paceTighterDesc")}
          side="top"
        >
          <button
            type="button"
            data-testid="pace-tighter-btn"
            aria-disabled={tighterDisabled ? "true" : undefined}
            onClick={() => {
              if (tighterDisabled) return;
              dispatchAction(t("cognitive.paceTighterPrompt"), {
                pace_delta_step: 1,
              });
            }}
            className={`inline-flex min-h-7 min-w-0 items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-xs font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] ${
              tighterDisabled
                ? "cursor-not-allowed text-[var(--muted-foreground)] opacity-50"
                : "text-[var(--muted-foreground)] hover:border-[var(--primary)] hover:bg-[var(--accent)] hover:text-[var(--foreground)]"
            }`}
          >
            <span className="break-words">{t("cognitive.paceTighter")}</span>
          </button>
        </Tooltip>
        <button
          type="button"
          data-testid="followup-go-deeper-btn"
          onClick={() =>
            dispatchAction(
              t(
                "Please go one step deeper into the underlying mechanism, boundary conditions, and common pitfalls.",
              ),
              {},
            )
          }
          className="inline-flex min-h-7 min-w-0 items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-xs font-medium text-[var(--muted-foreground)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:bg-[var(--accent)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
        >
          <Compass size={12.5} aria-hidden="true" className="shrink-0 text-[var(--primary)]" />
          <span className="break-words">{t("Go deeper")}</span>
        </button>
      </div>
    ) : null;

    const defaultCollapsedMicroCheck =
      turnPedagogyMeta.effective_band === "research_pro" ||
      materialKind === "paper" ||
      Boolean(turnPedagogyMeta.suppress_micro_check_bar);

    const handleAnalogyLens =
      isLastAssistant && hasActionHandler
        ? () =>
            dispatchAction(t("cognitive.lensAnalogyPrompt"), {
              cognitive_lens: "analogy",
              lens_selection_excerpt: proseAnswer.slice(0, 1200),
            })
        : undefined;

    const suggestDirection =
      turnPedagogyMeta.suggested_direction === "tighter"
        ? "tighter"
        : paceDelta > 0
          ? "tighter"
          : "simpler";

    return (
      <>
        {showMainBar ? (
          <div
            data-study-actions=""
            data-testid="turn-post-action-bar"
            className={isLastAssistant ? "mt-2.5" : "contents"}
          >
            {showMicroCheck ? (
              <TurnMicroCheckBar
                userPrompt={userPrompt}
                assistantAnswer={proseAnswer}
                sessionId={sessionId}
                turnId={turnId}
                materialId={materialId}
                materialTitle={materialTitle}
                materialKind={materialKind}
                locator={locator}
                isLastAssistant={isLastAssistant}
                onPrefillComposer={onPrefillComposer}
                overflowOnly={!isLastAssistant}
                defaultCollapsed={defaultCollapsedMicroCheck}
                onAnalogyLens={handleAnalogyLens}
              >
                {paceControls}
              </TurnMicroCheckBar>
            ) : (
              paceControls
            )}
            {isLastAssistant &&
              turnPedagogyMeta.suggest_default_update &&
              !offerDismissed && (
                <PaceSuggestUpdateAlert
                  direction={suggestDirection}
                  onDismiss={() => setOfferDismissed(true)}
                />
              )}
          </div>
        ) : null}
        {renderRefinementBar(showMainBar)}
        {renderAdaptiveCapsules(showMainBar)}
        {renderStepBranchEntry(
          showMainBar || showRefinementChips || showAdaptiveCapsules,
        )}
        {showAnalogyFeedback ? (
          <div className="mt-1.5" data-study-actions="">
            <AnalogyFeedbackStrip
              compact
              onFeedback={(action) => {
                void updateAccountLearningProfile({ analogy_feedback: action });
              }}
              onSwapAnalogy={() =>
                dispatchAction(t("cognitive.lensAnalogyPrompt"), {
                  cognitive_lens: "analogy",
                  explanation_move: "plain_analogy",
                  lens_selection_excerpt: proseAnswer.slice(0, 1200),
                })
              }
              onSwitchPureMath={() =>
                dispatchAction(
                  t("phase4_ui.chips.strictTextbookPrompt", {
                    defaultValue:
                      "请去掉通俗类比，仅按教材严谨定义、前提条件、核心公式与页码依据给出简明推导。",
                  }),
                  { explanation_move: "strict_textbook" },
                )
              }
            />
          </div>
        ) : null}
      </>
    );
  }

  // Legacy fallback when turnPedagogyMeta is omitted (historical records / r51, r58, r73 tests).
  const showMicroCheck =
    !compactActions &&
    !hasInteractiveMicrocard &&
    shouldShowTurnPedagogyBar(userPrompt, proseAnswer) &&
    (capability !== "mastery_path" || !hasMasteryQuestion);

  const showFollowupPills =
    isLastAssistant &&
    Boolean(onSendFollowup) &&
    proseAnswer.length >= MIN_SUBSTANTIVE_LENGTH &&
    capability !== "mastery_path" &&
    capability !== "video_lesson";

  const showMainBar = showMicroCheck || showFollowupPills;

  if (!showMainBar && !showRefinementChips && !showAdaptiveCapsules && !showStepBranchEntry) {
    return null;
  }

  const followups = showFollowupPills && onSendFollowup && (
    <div
      data-testid="guided-followup-bar"
      role="group"
      aria-label={t("Guided learning actions")}
      className="inline-flex min-w-0 flex-wrap items-center gap-1.5"
    >
      <button
        type="button"
        onClick={() =>
          onSendFollowup(
            t(
              "Please explain the core concept above more simply using an intuitive everyday analogy.",
            ),
          )
        }
        className="inline-flex min-h-7 min-w-0 items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--card)] px-2 py-1 text-xs font-medium text-[var(--muted-foreground)] transition-colors hover:border-[var(--primary)] hover:bg-[var(--accent)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
      >
        <Lightbulb size={13} aria-hidden="true" className="shrink-0 text-[var(--primary)]" />
        <span className="break-words">{t("Explain more simply")}</span>
      </button>
      <button
        type="button"
        onClick={() =>
          onSendFollowup(
            t(
              "Please go one step deeper into the underlying mechanism, boundary conditions, and common pitfalls.",
            ),
          )
        }
        className="inline-flex min-h-7 min-w-0 items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--card)] px-2 py-1 text-xs font-medium text-[var(--muted-foreground)] transition-colors hover:border-[var(--primary)] hover:bg-[var(--accent)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
      >
        <Compass size={13} aria-hidden="true" className="shrink-0 text-[var(--primary)]" />
        <span className="break-words">{t("Go deeper")}</span>
      </button>
    </div>
  );

  return (
    <>
      {showMainBar ? (
        <div
          data-study-actions=""
          data-testid="turn-post-action-bar"
          className={isLastAssistant ? "mt-2.5" : "contents"}
        >
          {showMicroCheck ? (
            <TurnMicroCheckBar
              userPrompt={userPrompt}
              assistantAnswer={cleanAnswer}
              sessionId={sessionId}
              turnId={turnId}
              materialId={materialId}
              materialTitle={materialTitle}
              materialKind={materialKind}
              locator={locator}
              isLastAssistant={isLastAssistant}
              onPrefillComposer={onPrefillComposer}
              overflowOnly={!isLastAssistant}
            >
              {followups}
            </TurnMicroCheckBar>
          ) : (
            followups
          )}
        </div>
      ) : null}
      {renderRefinementBar(showMainBar)}
      {renderAdaptiveCapsules(showMainBar)}
      {renderStepBranchEntry(
        showMainBar || showRefinementChips || showAdaptiveCapsules,
      )}
    </>
  );
}
