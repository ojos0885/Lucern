"use client";

import { ArrowUpRight, Sparkles } from "lucide-react";
import { useTranslation } from "react-i18next";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import {
  EXPERIENCE_CHAPTER_HOOKS,
  type ExperienceChapterKind,
  type ExperienceQuickHook,
} from "./sample-material-helpers";

export function ExperienceQuickHooksCard({
  kind,
  onTriggerHook,
  compact = false,
}: {
  kind: ExperienceChapterKind;
  onTriggerHook: (hook: ExperienceQuickHook) => void;
  compact?: boolean;
}) {
  const { t } = useTranslation();
  const hooks = EXPERIENCE_CHAPTER_HOOKS[kind];

  return (
    <section
      data-testid={`experience-quick-hooks-${kind}`}
      aria-label={t("readingSpeed.experience.hooksHeading")}
      className={`rounded-xl border border-[var(--border)] bg-[var(--background)] ${
        compact ? "p-3" : "p-3.5"
      }`}
    >
      <div className="flex items-center gap-1.5 text-xs font-semibold text-[var(--foreground)]">
        <Sparkles size={13} aria-hidden="true" className="shrink-0 text-[var(--primary)]" />
        <span>{t("readingSpeed.experience.hooksHeading")}</span>
      </div>
      <p className="mt-1 text-xs leading-relaxed text-[var(--muted-foreground)]">
        {t("readingSpeed.experience.hooksSub")}
      </p>
      <div className="mt-2.5 flex flex-col gap-1.5">
        {hooks.map((hook) => (
          <button
            key={hook.id}
            type="button"
            data-testid={`experience-hook-btn-${hook.id}`}
            onClick={() => onTriggerHook(hook)}
            className="flex w-full items-center justify-between gap-2 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-2 text-left text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
          >
            <span className="min-w-0 flex-1 leading-snug">
              <InlineMathText text={t(hook.labelKey)} />
            </span>
            <span className="inline-flex shrink-0 items-center gap-0.5 text-xs tabular-nums text-[var(--muted-foreground)]">
              <span>{t("m4.matrix.pageNumber", { page: hook.locator })}</span>
              <ArrowUpRight size={12} aria-hidden="true" />
            </span>
          </button>
        ))}
      </div>
    </section>
  );
}
