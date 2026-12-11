"use client";

import Link from "next/link";
import { useTranslation } from "react-i18next";
import { useCognitiveProfile } from "@/features/pedagogy/store/cognitive-profile-store";

export function WorkspaceMenuPaceStatus({
  active,
  onAdjust,
}: {
  active: string;
  onAdjust: () => void;
}) {
  const { t } = useTranslation();
  const { effectiveBand, effectiveSubBand } = useCognitiveProfile(active || undefined);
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

  return (
    <div className="flex items-center justify-between gap-2 px-3 py-1.5 text-xs text-[var(--muted-foreground)]">
      <span className="min-w-0 truncate">
        {t("cognitive.workspaceMenuStatus", { band: bandLabel })}
      </span>
      <Link
        href={active ? "/settings/workspace" : "/settings/general"}
        prefetch={false}
        onClick={onAdjust}
        className="shrink-0 font-medium text-[var(--primary)] hover:underline"
      >
        {t("cognitive.workspaceMenuAdjust")}
      </Link>
    </div>
  );
}
