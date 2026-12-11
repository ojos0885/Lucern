"use client";

import Link from "next/link";
import { useMemo } from "react";
import { useTranslation } from "react-i18next";
import { FeaturePage } from "@/components/layout/FeaturePage";
import SpaceDashboard from "@/components/space/SpaceDashboard";
import { PERSONALIZATION_GROUPS } from "@/components/space/dashboard-groups";
import { PersonalizationShelfIcon } from "@/components/sidebar/ShelfIcons";
import { useCognitiveProfile } from "@/features/pedagogy/store/cognitive-profile-store";

/** The account's own shelf: the same in every workspace. */
export function PersonalizationHub() {
  const { t } = useTranslation();
  const {
    effectiveBand,
    effectiveSubBand,
    effectiveUiPreset,
  } = useCognitiveProfile();

  const groups = useMemo(() => {
    if (effectiveUiPreset !== "focused_study") {
      return PERSONALIZATION_GROUPS;
    }
    return PERSONALIZATION_GROUPS.map((group) => ({
      ...group,
      items: group.items.map((item) =>
        item.key === "skills" ? { ...item, geekExtension: true } : item,
      ),
    }));
  }, [effectiveUiPreset]);

  const bandLabel =
    effectiveBand === "foundational"
      ? effectiveSubBand === "junior_high"
        ? `${t("cognitive.band.foundational.title")} · ${t("cognitive.band.foundationalJunior.label")}`
        : effectiveSubBand === "senior_high"
          ? `${t("cognitive.band.foundational.title")} · ${t("cognitive.band.foundationalSenior.label")}`
          : t("cognitive.band.foundational.title")
      : effectiveBand === "research_pro"
        ? t("cognitive.band.researchPro.title")
        : t("cognitive.band.undergradExam.title");

  const presetLabel =
    effectiveUiPreset === "focused_study"
      ? t("cognitive.surfacePreset.focused_study")
      : t("cognitive.surfacePreset.exam_prep");

  return (
    <FeaturePage>
      <div
        data-testid="personalization-pace-summary"
        className="mb-6 flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border)] pb-3 text-sm"
      >
        <div className="min-w-0">
          <span className="font-medium text-[var(--foreground)]">
            {t("cognitive.paceSummaryLabel")}
          </span>
          <span className="ml-2 text-[var(--muted-foreground)]">
            {bandLabel} · {presetLabel}
          </span>
        </div>
        <Link
          href="/settings/general"
          className="text-xs font-medium text-[var(--primary)] hover:underline"
        >
          {t("cognitive.workspaceMenuAdjust")}
        </Link>
      </div>
      <SpaceDashboard
        icon={PersonalizationShelfIcon}
        title={t("navigation.personalization")}
        description={t("navigation.personalizationIntro")}
        groups={groups}
      />
    </FeaturePage>
  );
}
