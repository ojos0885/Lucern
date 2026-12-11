"use client";

import { AlertCircle, Target } from "lucide-react";
import { useTranslation } from "react-i18next";
import { InlineMathText } from "@/shared/ui/InlineMathText";

export interface OverconfidentKcItem {
  kc_id: string;
  kc_name: string;
  module_id: string;
  trap_count: number;
  cbm_samples: number;
  overconfident_rate: number;
  last_trap_at: number;
  sample_entry_id: number | null;
  content_workspace_id?: string;
}

export interface OverconfidentBlindSpotsCardProps {
  items: OverconfidentKcItem[];
  subjectId: string;
  onInspectEntry: (entryId: number, contentWorkspaceId?: string) => void;
  onStartTargeted: (params: {
    subjectId?: string;
    moduleId?: string;
  }) => void;
}

export function OverconfidentBlindSpotsCard({
  items,
  subjectId,
  onInspectEntry,
  onStartTargeted,
}: OverconfidentBlindSpotsCardProps) {
  const { t } = useTranslation();
  const topItems = items.slice(0, 5);

  if (topItems.length === 0) {
    return null;
  }

  return (
    <section
      data-testid="overconfident-blind-spots-card"
      className="min-w-0 space-y-3 rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] p-4"
    >
      <div className="space-y-1">
        <div className="flex items-center gap-2 text-[14px] font-semibold text-[var(--foreground)]">
          <AlertCircle
            size={15}
            className="shrink-0 text-[var(--warning)]"
            aria-hidden="true"
          />
          <span>{t("phase1_ui.blindSpots.title")}</span>
        </div>
        <p className="text-[12.5px] leading-5 text-[var(--muted-foreground)]">
          {t("phase1_ui.blindSpots.subtitle")}
        </p>
      </div>

      <ul className="divide-y divide-[var(--border)]">
        {topItems.map((item, idx) => {
          const ratePct = Math.max(
            0,
            Math.min(100, Math.round((item.overconfident_rate || 0) * 100)),
          );
          const entryId = item.sample_entry_id;
          return (
            <li
              key={item.kc_id}
              data-testid={`blind-spot-row-${idx}`}
              className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-1 last:pb-1"
            >
              <div className="min-w-0 flex-1 space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-[14px] font-medium text-[var(--foreground)]">
                    <InlineMathText text={item.kc_name} inlineDisplayMath />
                  </span>
                  <span className="inline-flex items-center rounded-[var(--dt-radius-sm)] bg-[var(--warning-surface)] px-2 py-0.5 text-[12.5px] font-medium tabular-nums text-[var(--warning-foreground)]">
                    {`${ratePct}%`}
                  </span>
                </div>
                <p className="text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
                  {t("phase1_ui.blindSpots.trapStats", {
                    traps: item.trap_count,
                    rate: ratePct,
                    samples: item.cbm_samples,
                  })}
                </p>
              </div>

              <div className="flex shrink-0 flex-wrap items-center gap-2">
                {typeof entryId === "number" && entryId > 0 ? (
                  <button
                    type="button"
                    data-testid={`blind-spot-inspect-${idx}`}
                    onClick={() =>
                      item.content_workspace_id
                        ? onInspectEntry(entryId, item.content_workspace_id)
                        : onInspectEntry(entryId)
                    }
                    className="inline-flex min-h-[44px] items-center rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3 text-[13px] font-medium tabular-nums text-[var(--primary)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
                  >
                    {t("phase1_ui.blindSpots.inspectEntry", { entryId })}
                  </button>
                ) : null}

                <button
                  type="button"
                  data-testid={`blind-spot-practice-${idx}`}
                  onClick={() =>
                    onStartTargeted({
                      subjectId,
                      ...(item.module_id ? { moduleId: item.module_id } : {}),
                    })
                  }
                  className="inline-flex min-h-[44px] items-center gap-1.5 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-3 text-[13px] font-medium text-[var(--foreground)] transition-colors duration-150 motion-reduce:transition-none hover:border-[var(--primary)] hover:text-[var(--primary)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
                >
                  <Target size={14} aria-hidden="true" />
                  <span>{t("phase1_ui.blindSpots.practiceBtn")}</span>
                </button>
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
