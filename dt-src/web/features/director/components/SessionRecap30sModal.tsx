"use client";

import Link from "next/link";
import { ArrowRight, CheckCircle2, Clock, Sparkles } from "lucide-react";
import { useTranslation } from "react-i18next";
import type { SessionRecap30sPayload } from "@/features/director/transport/director-api";
import { scopedUrl } from "@/lib/workspace-scope";
import { Dialog } from "@/shared/ui/Dialog";

export interface SessionRecap30sModalProps {
  open: boolean;
  recap: SessionRecap30sPayload | null;
  workspaceId?: string;
  onClose: () => void;
}

export function SessionRecap30sModal({
  open,
  recap,
  workspaceId,
  onClose,
}: SessionRecap30sModalProps) {
  const { t, i18n } = useTranslation();
  const zh = !String(i18n?.language ?? "zh")
    .toLowerCase()
    .startsWith("en");

  if (!recap) return null;

  const summaryText = zh
    ? recap.summary_zh || recap.summary_en
    : recap.summary_en || recap.summary_zh;

  const nextHref = recap.next_step_href
    ? scopedUrl(recap.next_step_href, workspaceId)
    : scopedUrl("/learning/practice", workspaceId);

  return (
    <Dialog
      open={open}
      onClose={onClose}
      size="md"
      title={t("director.recap.title", {
        defaultValue: "30 秒学习收束小节",
      })}
      description={t("director.recap.subtitle", {
        defaultValue: "本轮领学已同步至长期记忆与节奏排期，随时可继续下一幕。",
      })}
      closeLabel={t("director.recap.closeLabel", { defaultValue: "关闭" })}
      footer={
        <div className="flex flex-wrap items-center justify-end gap-2">
          <button
            type="button"
            data-testid="director-recap-close-btn"
            onClick={onClose}
            className="inline-flex min-h-[40px] items-center rounded-xl border border-[var(--border)] bg-[var(--background)] px-3.5 text-[13px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)]"
          >
            {t("director.recap.closeBtn", { defaultValue: "稍后继续" })}
          </button>
          <Link
            href={nextHref}
            data-testid="director-recap-next-link"
            onClick={onClose}
            className="inline-flex min-h-[40px] items-center gap-1.5 rounded-xl bg-[var(--primary)] px-4 text-[13.5px] font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
          >
            <span>
              {t("director.recap.nextStepBtn", {
                defaultValue: "前往下一步",
              })}
            </span>
            <ArrowRight size={14} aria-hidden="true" />
          </Link>
        </div>
      }
    >
      <div data-testid="session-recap-30s-modal" className="space-y-4">
        <div className="grid grid-cols-3 gap-2.5">
          <div className="rounded-xl border border-[var(--border)] bg-[var(--background)] p-3">
            <div className="flex items-center gap-1.5 text-[12px] text-[var(--muted-foreground)]">
              <CheckCircle2
                size={13}
                className="text-[var(--success)]"
                aria-hidden="true"
              />
              <span>
                {t("director.recap.completedLabel", {
                  defaultValue: "已完成",
                })}
              </span>
            </div>
            <div className="mt-1 text-[18px] font-semibold tabular-nums text-[var(--foreground)]">
              {recap.completed_count}
            </div>
          </div>

          <div className="rounded-xl border border-[var(--border)] bg-[var(--background)] p-3">
            <div className="flex items-center gap-1.5 text-[12px] text-[var(--muted-foreground)]">
              <Clock size={13} aria-hidden="true" />
              <span>
                {t("director.recap.activeMinutesLabel", {
                  defaultValue: "专注时长",
                })}
              </span>
            </div>
            <div className="mt-1 text-[18px] font-semibold tabular-nums text-[var(--foreground)]">
              {t("director.recap.minutesValue", {
                minutes: recap.total_active_minutes,
                defaultValue: "{{minutes}} 分钟",
              })}
            </div>
          </div>

          <div className="rounded-xl border border-[var(--border)] bg-[var(--background)] p-3">
            <div className="flex items-center gap-1.5 text-[12px] text-[var(--muted-foreground)]">
              <Sparkles
                size={13}
                className="text-[var(--primary)]"
                aria-hidden="true"
              />
              <span>
                {t("director.recap.deferredLabel", {
                  defaultValue: "温和顺延",
                })}
              </span>
            </div>
            <div className="mt-1 text-[18px] font-semibold tabular-nums text-[var(--foreground)]">
              {recap.deferred_count + recap.skipped_count}
            </div>
          </div>
        </div>

        {summaryText ? (
          <div
            data-testid="director-recap-summary"
            className="rounded-xl border border-[var(--border)] bg-[var(--background)] px-3.5 py-3 text-[13.5px] leading-relaxed text-[var(--foreground)]"
          >
            {summaryText}
          </div>
        ) : null}

        {recap.mastered_kcs.length > 0 ? (
          <div className="space-y-1.5">
            <div className="text-[12.5px] font-medium text-[var(--foreground-secondary)]">
              {t("director.recap.masteredKcsLabel", {
                defaultValue: "本轮推进知识点",
              })}
            </div>
            <div className="flex flex-wrap gap-1.5">
              {recap.mastered_kcs.map((kc) => (
                <span
                  key={kc}
                  className="rounded-full bg-[var(--dt-state-verified-wash)] px-2.5 py-0.5 text-[12.5px] font-medium text-[var(--dt-state-verified)]"
                >
                  {kc}
                </span>
              ))}
            </div>
          </div>
        ) : null}

        {recap.deferred_kcs.length > 0 ? (
          <div className="space-y-1.5">
            <div className="text-[12.5px] font-medium text-[var(--foreground-secondary)]">
              {t("director.recap.deferredKcsLabel", {
                defaultValue: "已温和顺延（2–4 个学习日消化）",
              })}
            </div>
            <div className="flex flex-wrap gap-1.5">
              {recap.deferred_kcs.map((kc) => (
                <span
                  key={kc}
                  className="rounded-full bg-[var(--warning-surface)] px-2.5 py-0.5 text-[12.5px] font-medium text-[var(--warning-foreground)]"
                >
                  {kc}
                </span>
              ))}
            </div>
          </div>
        ) : null}
      </div>
    </Dialog>
  );
}
