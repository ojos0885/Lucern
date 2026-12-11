"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";
import type { CognitiveBand } from "@/features/pedagogy/model/types";
import { useCognitiveProfile } from "@/features/pedagogy/store/cognitive-profile-store";
import { InlineAlert } from "@/shared/ui/InlineAlert";

function nextWorkspaceBandForDirection(
  currentBand: CognitiveBand,
  direction: "simpler" | "tighter",
): { cognitive_band: CognitiveBand; sub_band?: "junior_high" | "senior_high" | "default" } {
  if (direction === "simpler") {
    if (currentBand === "research_pro") return { cognitive_band: "undergrad_exam", sub_band: "default" };
    if (currentBand === "undergrad_exam") return { cognitive_band: "foundational", sub_band: "senior_high" };
    return { cognitive_band: "foundational", sub_band: "junior_high" };
  }
  if (currentBand === "foundational") return { cognitive_band: "undergrad_exam", sub_band: "default" };
  return { cognitive_band: "research_pro", sub_band: "default" };
}

export function PaceSuggestUpdateAlert({
  direction,
  onDismiss,
}: {
  direction: "simpler" | "tighter";
  onDismiss: () => void;
}) {
  const { t } = useTranslation();
  const { effectiveBand, saving, updateWorkspace } = useCognitiveProfile();
  const [saved, setSaved] = useState(false);

  const handleUpdateWorkspace = async () => {
    const patch = nextWorkspaceBandForDirection(effectiveBand, direction);
    const updated = await updateWorkspace(patch);
    if (updated) {
      setSaved(true);
    }
  };

  if (saved) {
    return (
      <InlineAlert tone="success" role="status" className="mt-2 py-2 text-xs">
        {t("cognitive.savedNotice")}
      </InlineAlert>
    );
  }

  return (
    <InlineAlert
      tone="info"
      role="status"
      data-testid="pace-suggest-default-alert"
      className="mt-2 py-2 text-xs"
      action={
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            data-testid="pace-offer-update-btn"
            disabled={saving}
            onClick={() => void handleUpdateWorkspace()}
            className="inline-flex min-h-7 items-center rounded-[var(--dt-radius-md)] border border-[var(--primary)] bg-[var(--card)] px-2.5 py-1 text-xs font-medium text-[var(--primary)] transition-colors hover:bg-[var(--accent)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:opacity-50"
          >
            {t("cognitive.paceOfferUpdateBtn")}
          </button>
          <button
            type="button"
            data-testid="pace-offer-dismiss-btn"
            disabled={saving}
            onClick={onDismiss}
            className="inline-flex min-h-7 items-center rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-xs font-medium text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] disabled:opacity-50"
          >
            {t("cognitive.paceOfferDismissBtn")}
          </button>
        </div>
      }
    >
      {direction === "tighter"
        ? t("cognitive.paceOfferTighter")
        : t("cognitive.paceOfferSimpler")}
    </InlineAlert>
  );
}
