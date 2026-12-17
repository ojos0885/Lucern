"use client";

import { useState } from "react";
import { ArrowDown, CheckCircle2, Cpu, KeyRound, Link2, Mic, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  ObservedVisualStateChip,
  useObservedVisualState,
} from "@/components/visualize/ObservedVisualStateChip";
import type { SearchScopeRange } from "@/lib/search-scope";

export type CompanionFooterSlotKind =
  | "follow_bottom"
  | "observed_visual"
  | "section_checkpoint"
  | "no_model"
  | "linked_sessions";

export interface CompanionFooterSlotFlags {
  isScrolledAway: boolean;
  hasObservedVisual: boolean;
  showSectionEndCheckpoint: boolean;
  showNoModelBanner: boolean;
  linkedSessionCount: number;
}

const SLOT_PRIORITY: readonly CompanionFooterSlotKind[] = [
  "follow_bottom",
  "observed_visual",
  "section_checkpoint",
  "no_model",
  "linked_sessions",
];

/**
 * Pure priority resolver enforcing <= 1 status layer above the ReadingComposer.
 * Lower-priority active bars remain collapsed until higher ones clear or the user cycles.
 */
export function resolveCompanionFooterSlot(
  flags: CompanionFooterSlotFlags,
  preferredSlot?: CompanionFooterSlotKind | null,
): {
  active: CompanionFooterSlotKind | null;
  available: CompanionFooterSlotKind[];
} {
  const available: CompanionFooterSlotKind[] = [];
  if (flags.isScrolledAway) available.push("follow_bottom");
  if (flags.hasObservedVisual) available.push("observed_visual");
  if (flags.showSectionEndCheckpoint) available.push("section_checkpoint");
  if (flags.showNoModelBanner) available.push("no_model");
  if (flags.linkedSessionCount > 0) available.push("linked_sessions");

  if (!available.length) return { active: null, available };
  if (preferredSlot && available.includes(preferredSlot)) {
    return { active: preferredSlot, available };
  }
  const active = SLOT_PRIORITY.find((slot) => available.includes(slot)) ?? available[0];
  return { active, available };
}

export function CompanionFooterSlot({
  sessionKey,
  isScrolledAway,
  isStreaming,
  onJumpToBottom,
  showSectionEndCheckpoint,
  scopePageRange,
  onStartCheckpointDrill,
  onOpenFeynmanRubric,
  onDismissCheckpoint,
  showNoModelBanner,
  onConnectApiKey,
  onConnectLocal,
  linkedSessionCount,
}: {
  sessionKey: string | null;
  isScrolledAway: boolean;
  isStreaming: boolean;
  onJumpToBottom: () => void;
  showSectionEndCheckpoint: boolean;
  scopePageRange?: SearchScopeRange | null;
  onStartCheckpointDrill: () => void;
  onOpenFeynmanRubric?: () => void;
  onDismissCheckpoint: () => void;
  showNoModelBanner: boolean;
  onConnectApiKey: () => void;
  onConnectLocal: () => void;
  linkedSessionCount: number;
}) {
  const { t } = useTranslation();
  const observedVisual = useObservedVisualState(sessionKey);
  const hasObservedVisual = Boolean(observedVisual);
  const [preferredSlot, setPreferredSlot] = useState<CompanionFooterSlotKind | null>(null);

  const { active, available } = resolveCompanionFooterSlot(
    {
      isScrolledAway,
      hasObservedVisual,
      showSectionEndCheckpoint: Boolean(showSectionEndCheckpoint && scopePageRange),
      showNoModelBanner,
      linkedSessionCount,
    },
    preferredSlot,
  );

  if (!active) return null;

  const extraCount = Math.max(0, available.length - 1);
  const cycleSlot = () => {
    if (available.length <= 1) return;
    const idx = available.indexOf(active);
    const next = available[(idx + 1) % available.length];
    setPreferredSlot(next);
  };

  const cycleBadge = extraCount > 0 ? (
    <button
      type="button"
      data-testid="companion-footer-slot-cycle"
      aria-label={t("readingSpeed.footerSlot.moreAria", { count: extraCount })}
      onClick={cycleSlot}
      className="inline-flex h-6 shrink-0 items-center rounded-full border border-[var(--border)] bg-[var(--background)] px-1.5 text-xs font-medium tabular-nums text-[var(--muted-foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)]"
    >
      +{extraCount}
    </button>
  ) : null;

  return (
    <div
      data-testid="companion-footer-exclusive-slot"
      data-active-slot={active}
      data-slot-layer-count="1"
      className="mx-3 mb-1.5"
    >
      {active === "follow_bottom" && (
        <div
          data-testid="companion-footer-follow-bar"
          className="flex items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-xs"
        >
          <button
            type="button"
            data-testid="companion-follow-latest-btn"
            data-follow-pill=""
            onClick={onJumpToBottom}
            className="inline-flex min-h-7 flex-1 items-center justify-center gap-1.5 font-medium text-[var(--foreground)] transition-colors hover:text-[var(--primary)]"
          >
            <ArrowDown
              size={13}
              aria-hidden="true"
              className={isStreaming ? "text-[var(--primary)]" : "text-[var(--muted-foreground)]"}
            />
            <span>{t("readingSpeed.footerSlot.jumpLatest")}</span>
          </button>
          {cycleBadge}
        </div>
      )}

      {active === "observed_visual" && (
        <div className="flex items-center gap-1.5">
          <div className="min-w-0 flex-1">
            <ObservedVisualStateChip sessionKey={sessionKey} className="!px-0 !pt-0" />
          </div>
          {cycleBadge}
        </div>
      )}

      {active === "section_checkpoint" && scopePageRange && (
        <div
          data-testid="reading-section-end-checkpoint"
          className="flex items-center justify-between gap-2 rounded-xl border border-[var(--primary)] bg-[var(--secondary)] px-2.5 py-1.5 text-xs"
        >
          <div className="min-w-0 flex-1">
            <p
              title={t("closedLoop.readingSectionEndPrompt", {
                start: scopePageRange.pageFrom,
                end: scopePageRange.pageTo,
              })}
              className="truncate font-medium text-[var(--foreground)]"
            >
              {t("closedLoop.readingSectionEndPrompt", {
                start: scopePageRange.pageFrom,
                end: scopePageRange.pageTo,
              })}
            </p>
          </div>
          <div className="flex shrink-0 items-center gap-1.5">
            <button
              type="button"
              data-testid="reading-section-end-checkpoint-btn"
              onClick={onStartCheckpointDrill}
              className="inline-flex items-center gap-1 rounded-lg bg-[var(--primary)] px-2.5 py-1 text-xs font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
            >
              <CheckCircle2 size={12} aria-hidden="true" />
              <span>{t("closedLoop.readingSectionEndAction")}</span>
            </button>
            {onOpenFeynmanRubric && (
              <button type="button" data-testid="reading-section-end-feynman-btn" onClick={onOpenFeynmanRubric} className="inline-flex items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2 py-1 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]">
                <Mic size={12} aria-hidden="true" /><span>{t("feynmanRubric.triggerBtn")}</span>
              </button>
            )}
            {cycleBadge}
            <button
              type="button"
              data-testid="reading-section-end-checkpoint-dismiss"
              aria-label={t("Close")}
              onClick={onDismissCheckpoint}
              className="rounded-md p-1 text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
            >
              <X size={13} aria-hidden="true" />
            </button>
          </div>
        </div>
      )}

      {active === "no_model" && (
        <div
          data-testid="reading-no-model-banner"
          className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--secondary)] px-3 py-2 text-xs"
        >
          <span className="min-w-0 flex-1 truncate font-medium text-[var(--foreground)]">
            {t("sampleDemo.ownPdfNoModelTitle")}
          </span>
          <div className="flex shrink-0 items-center gap-1.5">
            <button
              type="button"
              onClick={onConnectApiKey}
              className="inline-flex items-center gap-1 rounded-lg bg-[var(--primary)] px-2.5 py-1 text-xs font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
            >
              <KeyRound size={12} aria-hidden="true" />
              <span>{t("sampleDemo.mountRealModelBtn")}</span>
            </button>
            <button
              type="button"
              onClick={onConnectLocal}
              className="inline-flex items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2 py-1 text-xs font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)]"
            >
              <Cpu size={12} aria-hidden="true" />
              <span>{t("r89.wizard.tabLocal")}</span>
            </button>
            {cycleBadge}
          </div>
        </div>
      )}

      {active === "linked_sessions" && (
        <div className="flex items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-xs text-[var(--muted-foreground)]">
          <span className="inline-flex min-w-0 items-center gap-1.5 truncate">
            <Link2 size={12} aria-hidden="true" className="shrink-0" />
            <span className="truncate">
              {t("Using {{count}} linked conversations as context", {
                count: linkedSessionCount,
              })}
            </span>
          </span>
          {cycleBadge}
        </div>
      )}
    </div>
  );
}
