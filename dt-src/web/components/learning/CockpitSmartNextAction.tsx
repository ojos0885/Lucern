"use client";

import Link from "next/link";
import { useMemo, useState, useSyncExternalStore } from "react";
import { ArrowRight, BookOpen, CalendarClock, Headphones, Sparkles, X, Zap } from "lucide-react";
import { useTranslation } from "react-i18next";
import { LEARNING_HUB } from "@/lib/learning-routes";
import { readPrincipalLocal } from "@/lib/principal-storage";
import {
  RECOVERY_PRINCIPAL_CHANGED,
  recoveryPrincipal,
} from "@/lib/recovery-principal";
import { scopedUrl } from "@/lib/workspace-scope";
import { InlineMathText } from "@/shared/ui/InlineMathText";

export interface CockpitSmartNextActionProps {
  attentionCount: number;
  dueMistakesCount: number;
  estimatedMinutes: number;
  resumeCard: {
    title: string;
    href: string;
    subtitle: string;
  } | null;
}

function subscribePrincipal(onChange: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  window.addEventListener(RECOVERY_PRINCIPAL_CHANGED, onChange);
  return () => window.removeEventListener(RECOVERY_PRINCIPAL_CHANGED, onChange);
}

function readSavedExamDaysLeft(): number | null {
  try {
    const raw = readPrincipalLocal("dt.examTriage.prefs");
    if (!raw) return null;
    const parsed = JSON.parse(raw) as { examDate?: string };
    if (!parsed.examDate) return null;
    const target = new Date(`${parsed.examDate}T00:00:00`);
    if (Number.isNaN(target.getTime())) return null;
    const diffDays = Math.ceil((target.getTime() - Date.now()) / 86_400_000);
    return diffDays >= 0 ? diffDays : null;
  } catch {
    return null;
  }
}

/**
 * R84.1 Zero-Token Anticipatory Next-Best-Action Strip (Horvitz Mixed-Initiative + Inline Explainability).
 * Eliminates opening-screen decision fatigue by highlighting the ONE highest-leverage action right now.
 */
export function CockpitSmartNextAction({
  attentionCount,
  dueMistakesCount,
  estimatedMinutes,
  resumeCard,
}: CockpitSmartNextActionProps) {
  const { t } = useTranslation();
  const [dismissed, setDismissed] = useState(false);
  const owner = useSyncExternalStore(subscribePrincipal, recoveryPrincipal, () => null);

  const recommendation = useMemo(() => {
    void owner;
    const examDaysLeft = readSavedExamDaysLeft();
    if (examDaysLeft !== null && examDaysLeft <= 10 && attentionCount > 0) {
      return {
        kind: "exam" as const,
        icon: CalendarClock,
        tone: "border-destructive/35 bg-[var(--danger-surface)]",
        badge: t("r84.cockpit.badgeExam", { days: examDaysLeft }),
        title: t("r84.cockpit.examTitle", { count: attentionCount }),
        reason: t("r84.cockpit.examReason"),
        primaryHref: scopedUrl(`${LEARNING_HUB}/practice`),
        primaryLabel: t("r84.cockpit.examCta"),
      };
    }
    if (dueMistakesCount >= 5 || attentionCount >= 6) {
      return {
        kind: "review" as const,
        icon: Zap,
        tone: "border-warning/35 bg-[var(--warning-surface)]",
        badge: t("r84.cockpit.badgeDue", { count: attentionCount, min: Math.max(3, estimatedMinutes) }),
        title: t("r84.cockpit.reviewTitle"),
        reason: t("r84.cockpit.reviewReason"),
        primaryHref: scopedUrl(`${LEARNING_HUB}/practice`),
        primaryLabel: t("r84.cockpit.reviewCta"),
        secondaryHref: scopedUrl(`${LEARNING_HUB}/practice?audio=1`),
        secondaryLabel: t("r84.cockpit.audioCta"),
      };
    }
    if (resumeCard) {
      return {
        kind: "resume" as const,
        icon: BookOpen,
        tone: "border-primary/30 bg-[color-mix(in_srgb,var(--primary)_7%,transparent)]",
        badge: t("r84.cockpit.badgeResume"),
        title: t("r84.cockpit.resumeTitle", { title: resumeCard.title }),
        reason: resumeCard.subtitle,
        primaryHref: resumeCard.href,
        primaryLabel: t("r84.cockpit.resumeCta"),
      };
    }
    return null;
  }, [attentionCount, dueMistakesCount, estimatedMinutes, resumeCard, t]);

  if (dismissed || !recommendation) return null;
  const Icon = recommendation.icon;

  return (
    <div
      data-testid="cockpit-smart-next-action"
      data-recommendation-kind={recommendation.kind}
      className={`flex flex-wrap items-center justify-between gap-3 rounded-2xl border px-4 py-3 text-xs ${recommendation.tone}`}
    >
      <div className="flex min-w-0 flex-1 items-start gap-2.5">
        <span className="mt-0.5 inline-flex size-7 shrink-0 items-center justify-center rounded-xl bg-[var(--card)] text-[var(--primary)] shadow-sm">
          <Icon size={14} />
        </span>
        <div className="min-w-0 flex-1 space-y-0.5">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="inline-flex items-center gap-1 rounded-full bg-[var(--card)] px-2 py-0.5 text-xs font-semibold text-[var(--primary)]">
              <Sparkles size={10} />
              {recommendation.badge}
            </span>
            <span className="truncate font-semibold text-[var(--foreground)]">
              <InlineMathText text={recommendation.title} inlineDisplayMath />
            </span>
          </div>
          <p className="truncate text-xs text-[var(--muted-foreground)]">
            <InlineMathText text={recommendation.reason} inlineDisplayMath />
          </p>
        </div>
      </div>

      <div className="flex shrink-0 items-center gap-1.5">
        {"secondaryHref" in recommendation && recommendation.secondaryHref && (
          <Link
            href={recommendation.secondaryHref}
            className="inline-flex items-center gap-1 rounded-xl border border-[var(--border)] bg-[var(--card)] px-2.5 py-1.5 text-xs font-medium hover:border-[var(--primary)]"
          >
            <Headphones size={12} className="text-[var(--primary)]" />
            <span>{recommendation.secondaryLabel}</span>
          </Link>
        )}
        <Link
          href={recommendation.primaryHref}
          data-testid="cockpit-smart-next-cta"
          className="inline-flex items-center gap-1 rounded-xl bg-[var(--primary)] px-3 py-1.5 text-xs font-semibold text-[var(--primary-foreground)] hover:opacity-90"
        >
          <span>{recommendation.primaryLabel}</span>
          <ArrowRight size={12} />
        </Link>
        <button
          type="button"
          aria-label={t("Close")}
          onClick={() => setDismissed(true)}
          className="inline-flex size-7 items-center justify-center rounded-lg text-[var(--muted-foreground)] hover:bg-[var(--muted)]"
        >
          <X size={13} />
        </button>
      </div>
    </div>
  );
}
