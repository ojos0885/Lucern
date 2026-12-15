"use client";

import { useState } from "react";
import {
  Check,
  Copy,
  HelpCircle,
  ListChecks,
  MapPin,
  RefreshCw,
  Sigma,
  Sparkles,
  Square,
  ThumbsUp,
  Waypoints,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { AnalogyFeedbackStrip } from "@/features/pedagogy/components/AnalogyFeedbackStrip";
import type { AnalogyFeedbackAction } from "@/features/pedagogy/model/types";
import { copyText } from "@/lib/clipboard";
import type {
  FastAskAnchorRef,
  FastAskSelfRating,
  FastAskTurn,
  PrereqConcept,
} from "@/lib/reading-fast-ask";

export type FastAskUpgradeAction = "derivation" | "visual" | "quiz";

const CAPSULE_BARE_LATEX_RE =
  /\\(?:xi|Xi|lambda|Lambda|sigma|Sigma|alpha|beta|gamma|Gamma|delta|Delta|theta|Theta|mu|pi|Pi|phi|Phi|psi|Psi|omega|Omega|epsilon|varepsilon|rho|tau|det|sqrt|frac|sum|int|lim|log|exp|sin|cos|tan|operatorname|mathbb|mathcal|mathbf|mathrm|text|bar|hat|vec|tilde|cdot|times|mid|in|notin|subset|forall|exists|partial|nabla|approx|sim|le|leq|ge|geq|neq|to|rightarrow|infty)\b/;

/**
 * Normalize inline math delimiters in prerequisite concept capsules so KaTeX
 * always renders symbols cleanly and raw `$f(\xi)$` / `\(f(\xi)\)` strings never leak to the UI.
 */
export function normalizeConceptCapsuleMath(raw: string): string {
  let text = String(raw || "").trim();
  if (!text) return "";
  // Unwrap markdown backticks around math tokens (e.g. `` `$f'(\xi)$` `` -> `$f'(\xi)$`)
  // so InlineMathText does not treat them as literal inline code spans.
  text = text.replace(/`\s*(\$\$?[^`\n]+?\$\$?|\\\([^`\n]+?\\\)|\\\[[^`\n]+?\\\])\s*`/g, "$1");
  // Convert \(...\) and \[...\] and $$...$$ into compact inline $...$ inside capsules.
  text = text.replace(/\\\(([\s\S]+?)\\\)/g, (_m, inner: string) => `$${inner.trim()}$`);
  text = text.replace(/\\\[([\s\S]+?)\\\]/g, (_m, inner: string) => `$${inner.trim()}$`);
  text = text.replace(/\$\$([\s\S]+?)\$\$/g, (_m, inner: string) => `$${inner.trim()}$`);
  // Tighten single-sided or double-sided spaces inside single-dollar delimiters (`$ f(\xi)$`, `$f(\xi) $`, `$ f(\xi) $`).
  text = text.replace(/(?<!\\)\$\s*([^$\n]+?)\s*(?<!\\)\$/g, (_m, inner: string) => {
    const trimmed = inner.trim();
    return trimmed ? `$${trimmed}$` : "";
  });
  // If raw LaTeX command exists without $ delimiters, wrap the math expression safely.
  if (!text.includes("$") && CAPSULE_BARE_LATEX_RE.test(text)) {
    text = text.replace(
      /((?:\\?[A-Za-z0-9_^{}()[\]=+\-*/.,|']+(?:\s*(?:=|≤|≥|<|>|\+|-)\s*\\?[A-Za-z0-9_^{}()[\]=+\-*/.,|']+)*)*\\[A-Za-z]+(?:\{[^}]*\})*(?:[A-Za-z0-9_^{}()[\]=+\-*/.,|']*)*)/g,
      (match) => `$${match.trim()}$`,
    );
  }
  // Remove any leftover unbalanced `$` to guarantee zero raw LaTeX dollar leaks.
  if ((text.match(/(?<!\\)\$/g) ?? []).length % 2 === 1) {
    text = text.replace(/(?<!\\)\$/g, "");
  }
  return text;
}

export function FastAskThread({
  turns,
  onAskPrereq,
  onUpgrade,
  onRate,
  onRephrase,
  onCancel,
  onClear,
  onJumpToAnchor,
  onAnalogyFeedback,
  onSwapAnalogy,
  onSwitchPureMath,
}: {
  turns: FastAskTurn[];
  onAskPrereq: (concept: PrereqConcept, turn: FastAskTurn) => void;
  onUpgrade: (action: FastAskUpgradeAction, turn: FastAskTurn) => void;
  onRate: (turnId: string, rating: FastAskSelfRating) => void;
  onRephrase: (turn: FastAskTurn) => void;
  onCancel: () => void;
  onClear: () => void;
  onJumpToAnchor?: (anchor: FastAskAnchorRef) => void;
  onAnalogyFeedback?: (action: AnalogyFeedbackAction, turn: FastAskTurn) => void;
  onSwapAnalogy?: (turn: FastAskTurn) => void;
  onSwitchPureMath?: (turn: FastAskTurn) => void;
}) {
  const { t } = useTranslation();
  const [copiedId, setCopiedId] = useState<string | null>(null);

  if (!turns.length) return null;

  return (
    <section
      data-testid="reading-fast-ask-thread"
      aria-label={t("readingSpeed.fastAsk.badge")}
      className="mb-3 space-y-3"
    >
      <div className="flex items-center justify-between gap-2 px-0.5">
        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--muted-foreground)]">
          <Sparkles size={12} aria-hidden="true" className="text-[var(--primary)]" />
          <span>{t("readingSpeed.fastAsk.badge")}</span>
        </span>
        <button
          type="button"
          data-testid="reading-fast-ask-clear-btn"
          onClick={onClear}
          className="inline-flex h-6 items-center gap-1 rounded-md px-1.5 text-xs text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
        >
          <X size={12} aria-hidden="true" />
          <span>{t("readingSpeed.fastAsk.clear")}</span>
        </button>
      </div>

      {turns.map((turn) => {
        const isOffline = turn.source === "prebaked_offline";
        return (
          <article
            key={turn.id}
            data-testid={`fast-ask-turn-${turn.id}`}
            data-fast-ask-turn="true"
            className="space-y-2.5 rounded-xl border border-[var(--border)] bg-[var(--background)] p-3 text-xs"
          >
            {/* Question header + clickable warm amber anchor */}
            <div data-user-message="true" className="space-y-1.5">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <p className="min-w-0 flex-1 text-[13px] font-medium leading-snug text-[var(--foreground)]">
                  <InlineMathText text={turn.question} />
                </p>
                {turn.anchor && onJumpToAnchor && (
                  <button
                    type="button"
                    data-testid={`fast-ask-anchor-btn-${turn.id}`}
                    aria-label={t("readingSpeed.fastAsk.anchorJumpAria", {
                      page: turn.anchor.locator,
                    })}
                    onClick={() => onJumpToAnchor(turn.anchor!)}
                    className="inline-flex shrink-0 items-center gap-1 rounded-full border border-[var(--dt-bridge-ochre)] bg-[var(--dt-bridge-ochre-wash)] px-2 py-0.5 text-xs font-medium text-[var(--warning-foreground)] transition-colors hover:bg-[var(--warning-surface)]"
                  >
                    <MapPin size={11} aria-hidden="true" />
                    <span className="tabular-nums">
                      {t("readingSpeed.fastAsk.anchorBadge", {
                        page: turn.anchor.locator,
                      })}
                    </span>
                  </button>
                )}
              </div>
              {turn.contextExcerpt && (
                <p className="line-clamp-2 rounded-md border-l-2 border-[var(--dt-bridge-ochre)] bg-[var(--dt-bridge-ochre-wash)] px-2 py-1 text-xs text-[var(--foreground-secondary)]">
                  “{turn.contextExcerpt}”
                </p>
              )}
              {turn.imagePreviewDataUrl && (
                /* eslint-disable-next-line @next/next/no-img-element */
                <img
                  src={turn.imagePreviewDataUrl}
                  alt={t("readingSpeed.fastAsk.anchorBadge", { page: turn.locator })}
                  className="max-h-20 rounded-md border border-[var(--border)] bg-[var(--card)] object-contain p-1"
                />
              )}
            </div>

            {/* Answer body (marked with data-ai-answer-body for Entry #3 secondary text selection) */}
            <div
              data-ai-answer-body="true"
              data-fast-ask-answer-locator={turn.locator}
              className="space-y-2 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-2.5 leading-relaxed text-[var(--foreground)]"
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-1.5 text-xs text-[var(--muted-foreground)]">
                  <span>{t("readingSpeed.fastAsk.badge")}</span>
                  {isOffline && (
                    <span className="rounded-full border border-[var(--border)] bg-[var(--secondary)] px-1.5 py-0.5 text-xs text-[var(--foreground-secondary)]">
                      {t("readingSpeed.fastAsk.offlineBadge")}
                    </span>
                  )}
                </div>
                {turn.streaming && (
                  <button
                    type="button"
                    data-testid="fast-ask-stop-btn"
                    onClick={onCancel}
                    className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-0.5 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
                  >
                    <Square size={10} fill="currentColor" aria-hidden="true" />
                    <span>{t("readingSpeed.fastAsk.stop")}</span>
                  </button>
                )}
              </div>

              {turn.answer ? (
                <div
                  data-testid="fast-ask-answer-text"
                  className="space-y-1.5 text-[13px] leading-[1.65] text-[var(--foreground)]"
                >
                  {turn.answer.split(/\n{2,}/).map((para, idx) => (
                    <p key={idx}>
                      <InlineMathText text={para.trim()} />
                    </p>
                  ))}
                </div>
              ) : turn.streaming ? (
                <p className="text-xs text-[var(--muted-foreground)]">
                  {t("readingSpeed.fastAsk.streaming")}
                </p>
              ) : turn.errorMessage ? (
                <p className="text-xs text-[var(--destructive)]">{turn.errorMessage}</p>
              ) : null}

              {turn.copyablePrompt && !turn.streaming && (
                <div className="pt-1">
                  <button
                    type="button"
                    onClick={() => {
                      void copyText(turn.copyablePrompt ?? "");
                      setCopiedId(turn.id);
                      window.setTimeout(() => {
                        setCopiedId((cur) => (cur === turn.id ? null : cur));
                      }, 1500);
                    }}
                    className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-1 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
                  >
                    {copiedId === turn.id ? (
                      <Check size={12} aria-hidden="true" />
                    ) : (
                      <Copy size={12} aria-hidden="true" />
                    )}
                    <span>
                      {copiedId === turn.id
                        ? t("readingSpeed.fastAsk.copiedPrompt")
                        : t("readingSpeed.fastAsk.copyPrompt")}
                    </span>
                  </button>
                </div>
              )}
            </div>

            {/* 2-3 clickable Prerequisite Concept capsules with KaTeX rendering */}
            {!turn.streaming && turn.prereqConcepts.length > 0 && (
              <div
                data-testid="fast-ask-prereq-concepts"
                className="space-y-1.5"
              >
                <div className="text-xs font-medium text-[var(--muted-foreground)]">
                  {t("readingSpeed.fastAsk.prereqHeading")}
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  {turn.prereqConcepts.slice(0, 3).map((concept) => {
                    const safeLabel = normalizeConceptCapsuleMath(concept.label);
                    return (
                      <button
                        key={concept.id}
                        type="button"
                        data-testid={`fast-ask-prereq-${concept.id}`}
                        aria-label={t("readingSpeed.fastAsk.prereqAria", {
                          label: concept.label.replace(/\$/g, ""),
                        })}
                        onClick={() => onAskPrereq(concept, turn)}
                        className="inline-flex min-h-7 max-w-full items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
                      >
                        <InlineMathText text={safeLabel} />
                      </button>
                    );
                  })}
                </div>
                {/* Cognitive Analogy Bridge lightweight feedback strip */}
                {turn.analogyApplied && (
                  <AnalogyFeedbackStrip
                    compact
                    onFeedback={(action) => onAnalogyFeedback?.(action, turn)}
                    onSwapAnalogy={() => onSwapAnalogy?.(turn)}
                    onSwitchPureMath={() => onSwitchPureMath?.(turn)}
                  />
                )}
              </div>
            )}

            {/* 3 On-Demand Upgrade Chips + Restrained Local Self-Rating */}
            {!turn.streaming && (
              <div className="space-y-2 border-t border-[var(--border)] pt-2">
                <div
                  data-testid="fast-ask-upgrade-chips"
                  className="flex flex-wrap items-center gap-1.5"
                >
                  <button
                    type="button"
                    data-testid="fast-ask-upgrade-derivation"
                    onClick={() => onUpgrade("derivation", turn)}
                    className="inline-flex h-7 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
                  >
                    <Sigma size={12} aria-hidden="true" />
                    <span>{t("readingSpeed.fastAsk.upgradeDerivation")}</span>
                  </button>
                  <button
                    type="button"
                    data-testid="fast-ask-upgrade-visual"
                    onClick={() => onUpgrade("visual", turn)}
                    className="inline-flex h-7 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
                  >
                    <Waypoints size={12} aria-hidden="true" />
                    <span>{t("readingSpeed.fastAsk.upgradeVisual")}</span>
                  </button>
                  <button
                    type="button"
                    data-testid="fast-ask-upgrade-quiz"
                    onClick={() => onUpgrade("quiz", turn)}
                    className="inline-flex h-7 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
                  >
                    <ListChecks size={12} aria-hidden="true" />
                    <span>{t("readingSpeed.fastAsk.upgradeQuiz")}</span>
                  </button>
                </div>

                {/* Local-only self-assessment switch (never mutates FSRS) */}
                <div
                  role="group"
                  aria-label={t("readingSpeed.fastAsk.selfRatingGroupAria")}
                  data-testid="fast-ask-self-rating"
                  className="flex flex-wrap items-center justify-between gap-2"
                >
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      data-testid={`fast-ask-rate-understood-${turn.id}`}
                      aria-pressed={turn.selfRating === "understood"}
                      onClick={() => onRate(turn.id, "understood")}
                      className={`inline-flex h-7 items-center gap-1 rounded-full border px-2.5 text-xs font-medium transition-colors ${
                        turn.selfRating === "understood"
                          ? "border-[var(--success)] bg-[var(--secondary)] text-[var(--success)]"
                          : "border-[var(--border)] bg-[var(--card)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                      }`}
                    >
                      <ThumbsUp size={12} aria-hidden="true" />
                      <span>{t("readingSpeed.fastAsk.understood")}</span>
                    </button>
                    <button
                      type="button"
                      data-testid={`fast-ask-rate-confused-${turn.id}`}
                      aria-pressed={turn.selfRating === "confused"}
                      onClick={() => onRate(turn.id, "confused")}
                      className={`inline-flex h-7 items-center gap-1 rounded-full border px-2.5 text-xs font-medium transition-colors ${
                        turn.selfRating === "confused"
                          ? "border-[var(--dt-bridge-ochre)] bg-[var(--warning-surface)] text-[var(--warning-foreground)]"
                          : "border-[var(--border)] bg-[var(--card)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                      }`}
                    >
                      <HelpCircle size={12} aria-hidden="true" />
                      <span>{t("readingSpeed.fastAsk.confused")}</span>
                    </button>
                  </div>
                  {turn.selfRating === "understood" && (
                    <span
                      data-testid="fast-ask-understood-local-hint"
                      className="text-xs text-[var(--muted-foreground)]"
                    >
                      {t("readingSpeed.fastAsk.understoodHint")}
                    </span>
                  )}
                </div>

                {turn.selfRating === "confused" && (
                  <div
                    data-testid="fast-ask-confused-guide"
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--border)] bg-[var(--secondary)] px-2.5 py-1.5"
                  >
                    <span className="text-xs text-[var(--foreground-secondary)]">
                      {t("readingSpeed.fastAsk.confusedGuide")}
                    </span>
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        data-testid="fast-ask-confused-rephrase-btn"
                        onClick={() => onRephrase(turn)}
                        className="inline-flex h-7 items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--card)] px-2 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
                      >
                        <RefreshCw size={11} aria-hidden="true" />
                        <span>{t("readingSpeed.fastAsk.rephraseBtn")}</span>
                      </button>
                      <button
                        type="button"
                        data-testid="fast-ask-confused-derivation-btn"
                        onClick={() => onUpgrade("derivation", turn)}
                        className="inline-flex h-7 items-center gap-1 rounded-md bg-[var(--primary)] px-2 text-xs font-medium text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
                      >
                        <span>{t("readingSpeed.fastAsk.upgradeDerivation")}</span>
                      </button>
                    </div>
                  </div>
                )}
                {/* Cognitive Analogy Bridge lightweight feedback strip */}
                {turn.analogyApplied && (
                  <AnalogyFeedbackStrip
                    compact
                    onFeedback={(action) => onAnalogyFeedback?.(action, turn)}
                    onSwapAnalogy={() => onSwapAnalogy?.(turn)}
                    onSwitchPureMath={() => onSwitchPureMath?.(turn)}
                  />
                )}
              </div>
            )}
          </article>
        );
      })}
    </section>
  );
}
