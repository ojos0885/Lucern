"use client";

import { useTranslation } from "react-i18next";
import type { TrustPostureMeta } from "@/features/pedagogy/model/types";

export interface TrustPostureRibbonProps {
  posture: TrustPostureMeta | null | undefined;
}

export function TrustPostureRibbon({ posture }: TrustPostureRibbonProps) {
  const { t } = useTranslation();

  if (!posture) return null;
  // verification_conflict is exclusively rendered by RuntimeTurnGuardBanner.
  if (
    posture.posture === "verification_conflict" ||
    posture.consistency_status === "mismatch"
  ) {
    return null;
  }

  const locatorCount = posture.locator_count ?? 0;

  let borderClass = "border-l-2 border-[var(--border)]";
  let label = t("pedagogy.trust.general");

  if (posture.posture === "exploration") {
    borderClass = "border-l-2 border-dashed border-[var(--warning)]";
    label = t("pedagogy.trust.exploration");
  } else if (posture.epistemic_fallback_triggered) {
    borderClass = "border-l-2 border-[var(--info)]";
    label = t("pedagogy.trust.hybridFallback");
  } else if (posture.posture === "grounded" && locatorCount >= 1) {
    borderClass = "border-l-2 border-[var(--success)]";
    label = t("pedagogy.trust.grounded", { count: locatorCount });
  } else if (posture.posture === "grounded") {
    borderClass = "border-l-2 border-[var(--warning)]";
    label = t("pedagogy.trust.unverifiedClaims");
  }

  return (
    <p
      data-testid="trust-posture-ribbon"
      data-posture={posture.posture}
      className={`mt-2 pl-2.5 text-xs leading-4 tabular-nums text-[var(--muted-foreground)] ${borderClass}`}
    >
      {label}
    </p>
  );
}
